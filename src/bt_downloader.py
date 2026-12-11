"""Local aria2 service and the BitTorrent download tab."""
import base64
import http.client
import json
import ntpath
import os
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from urllib.parse import parse_qs, urlsplit
from preferences import DEFAULTS, normalize_proxy, is_reserved_name, validate_save_name

TERMINAL = {'complete', 'error', 'removed'}
PUBLIC_TRACKERS = ('udp://tracker.opentrackr.org:1337/announce,'
                   'udp://tracker.torrent.eu.org:451/announce,'
                   'udp://open.stealth.si:80/announce,'
                   'udp://explodie.org:6969/announce')


class EngineError(RuntimeError):
    pass


class Aria2:
    def __init__(self):
        self.process = None
        self.runtime = None

    def start(self):
        if self.process is not None:
            if self.process.poll() is not None:
                raise EngineError('aria2 已退出，请重启程序')
            return
        base = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).parent
        bundled = base / 'aria2' / 'aria2c.exe'
        executable = str(bundled) if bundled.is_file() else shutil.which('aria2c')
        if not executable:
            raise EngineError('找不到 aria2c，请完整解压便携版')
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            self.port = listener.getsockname()[1]
        self.secret = secrets.token_urlsafe(32)
        self.runtime = tempfile.TemporaryDirectory(prefix='xiaolu-bt-')
        dht_file = Path(self.runtime.name) / 'dht.dat'
        cache = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'xiaoluJMDownloader'
        self.dht_cache = cache / 'dht.dat'
        try:
            shutil.copyfile(self.dht_cache, dht_file)
        except OSError:
            pass
        try:
            self.process = subprocess.Popen(
                [executable, '--no-conf=true', '--enable-rpc=true',
                 '--rpc-listen-all=false', '--rpc-allow-origin-all=false',
                 f'--rpc-listen-port={self.port}', f'--rpc-secret={self.secret}',
                 '--rpc-max-request-size=12M',
                 '--max-concurrent-downloads=3', '--max-download-result=1000',
                 '--enable-dht=true', '--enable-dht6=false',
                 '--dht-entry-point=dht.transmissionbt.com:6881',
                 f'--dht-file-path={dht_file}'],
                cwd=self.runtime.name, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            for _ in range(30):
                if self.process.poll() is not None:
                    break
                try:
                    self.call('getVersion')
                    return
                except (OSError, http.client.HTTPException, EngineError):
                    time.sleep(0.1)
            raise EngineError('无法启动本地 aria2 下载服务')
        except Exception:
            self.close()
            raise

    def call(self, method, *params):
        request = {'jsonrpc': '2.0', 'id': 1, 'method': 'aria2.' + method,
                   'params': ['token:' + self.secret, *params]}
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=2)
        try:
            connection.request('POST', '/jsonrpc', json.dumps(request),
                               {'Content-Type': 'application/json'})
            response = json.load(connection.getresponse())
        finally:
            connection.close()
        if 'error' in response:
            raise EngineError(response['error']['message'])
        return response['result']

    def close(self):
        running = self.process is not None and self.process.poll() is None
        try:
            if running:
                try:
                    self.call('shutdown')
                    self.process.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired, http.client.HTTPException, EngineError):
                    self.process.terminate()
                    self.process.wait(timeout=3)
        finally:
            self.process = None
            if self.runtime:
                if running:
                    saved = Path(self.runtime.name) / 'dht.dat'
                    if saved.is_file():
                        try:
                            self.dht_cache.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copyfile(saved, self.dht_cache)
                        except OSError:
                            pass
                self.runtime.cleanup()
                self.runtime = None


def sizes(value):
    number = int(value)
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if number < 1024 or unit == 'TiB':
            return f'{number:.1f} {unit}'
        number /= 1024


def bt_options(folder, seed):
    return {'dir': str(folder), 'seed-time': '60' if seed else '0',
            'seed-ratio': '1.0', 'file-allocation': 'none',
            'allow-overwrite': 'false', 'auto-file-renaming': 'false',
            'rpc-save-upload-metadata': 'false'}


def bt_output_paths(folder, original, names):
    targets = {}
    seen = set()
    for index, path in original.items():
        name = names.get(index)
        target = path.with_name(name + path.suffix) if name else path
        if name and len(target.name.encode('utf-16-le')) // 2 > 255:
            raise ValueError(f'“{target.name}”加上扩展名后过长。')
        normalized = ntpath.normcase(str(target))
        if normalized in seen:
            raise ValueError(f'“{target}”与另一个文件的保存路径重复。')
        seen.add(normalized)
        absolute = folder / target
        if not absolute.resolve().is_relative_to(folder) or os.path.lexists(absolute):
            raise ValueError(f'“{target}”的保存路径已存在或不可用。')
        targets[index] = target
    for target in targets.values():
        if any(ntpath.normcase(str(parent)) in seen for parent in target.parents):
            raise ValueError(f'“{target}”与另一个文件的保存路径冲突。')
    return targets


def http_proxy(value):
    return normalize_proxy(value, ('http',))


def read_torrent(path):
    with path.open('rb') as source:
        data = source.read(8 * 1024 * 1024 + 1)
    if not data.startswith(b'd'):
        raise EngineError('文件不是有效的 .torrent 种子，或文件内容已损坏')
    if len(data) > 8 * 1024 * 1024:
        raise EngineError('种子文件超过 8 MiB')
    return base64.b64encode(data).decode('ascii')


class BTPage(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=20)
        self.engine = Aria2()
        self.commands = queue.Queue()
        self.results = queue.Queue()
        self.worker = None
        self.tasks = {}
        self.pending = False
        self.closing = False
        self.files_dialog = None
        self.folder = tk.StringVar(value=str(Path.home() / 'Downloads' / 'xiaoluJMDownloader' / 'BT'))
        self.magnet = tk.StringVar()
        self.proxy = tk.StringVar()
        self.tracker_timeout = DEFAULTS['bt_tracker_timeout']
        self.start_timeout = DEFAULTS['bt_start_timeout']
        self.public_trackers = tk.BooleanVar(value=False)
        self.seed = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value='导入种子或磁力链接后选择文件。')
        self.columnconfigure(1, weight=1)
        self.rowconfigure(6, weight=1)
        ttk.Label(self, text='保存位置').grid(row=0, column=0, sticky='w', padx=(0, 12))
        ttk.Entry(self, textvariable=self.folder).grid(row=0, column=1, sticky='ew')
        ttk.Button(self, text='浏览…', command=self.browse).grid(row=0, column=2, padx=(8, 0))
        ttk.Label(self, text='磁力链接').grid(row=1, column=0, sticky='w', pady=10)
        ttk.Entry(self, textvariable=self.magnet).grid(row=1, column=1, sticky='ew')
        ttk.Button(self, text='解析磁力', command=self.add_magnet).grid(row=1, column=2, padx=(8, 0))
        ttk.Label(self, text='HTTP 代理').grid(row=2, column=0, sticky='w')
        ttk.Entry(self, textvariable=self.proxy).grid(row=2, column=1, sticky='ew')
        actions = ttk.Frame(self)
        actions.grid(row=3, column=0, columnspan=3, sticky='ew', pady=(10, 8))
        self.torrent_button = ttk.Button(actions, text='打开 .torrent', command=self.add_torrent)
        self.torrent_button.pack(side='left')
        ttk.Checkbutton(actions, text='下载完成后做种（最多 60 分钟或分享率达到 1）',
                        variable=self.seed).pack(side='left', padx=14)
        ttk.Label(actions, text='代理用于 HTTP(S) 请求，BT 节点和 DHT 直连。').pack(side='left')
        ttk.Checkbutton(self, text='补充公开 Tracker（仅用于公开种子）',
                        variable=self.public_trackers).grid(row=4, column=0, columnspan=3, sticky='w')
        buttons = ttk.Frame(self)
        buttons.grid(row=5, column=0, columnspan=3, sticky='w', pady=10)
        for label, action in [('选择文件', self.choose_files), ('补充种子…', self.supply_torrent), ('暂停', self.pause),
                              ('继续', self.resume), ('移除任务', self.remove),
                              ('打开任务目录', self.open_folder), ('诊断…', self.diagnose)]:
            ttk.Button(buttons, text=label, command=action).pack(side='left', padx=(0, 8))
        table_box = ttk.Frame(self)
        table_box.grid(row=6, column=0, columnspan=3, sticky='nsew')
        self.table = ttk.Treeview(table_box, show='headings', selectmode='browse',
                                 columns=('name', 'status', 'progress', 'down', 'up', 'peers'))
        scroll = ttk.Scrollbar(table_box, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.table.pack(side='left', fill='both', expand=True)
        for key, label, width in [('name', '名称', 270), ('status', '状态', 160),
                                  ('progress', '进度', 85), ('down', '下载速度', 105),
                                  ('up', '上传速度', 105), ('peers', '连接 / 做种', 95)]:
            self.table.heading(key, text=label)
            self.table.column(key, width=width, minwidth=40, stretch=key in ('name', 'status'))
        self.table.bind('<Double-1>', lambda _: self.choose_files())
        ttk.Label(self, textvariable=self.status, wraplength=850).grid(
            row=7, column=0, columnspan=3, sticky='w', pady=(12, 0))
        self.after(200, self.poll)

    def submit(self, command, callback, *, report_errors=True):
        if self.closing and report_errors:
            return
        if self.worker is None:
            self.worker = threading.Thread(target=self.run_commands, daemon=True)
            self.worker.start()
        self.commands.put((command, callback, report_errors))

    def run_commands(self):
        while True:
            item = self.commands.get()
            if item is None:
                return
            command, callback, report_errors = item
            try:
                self.results.put((callback, command(), None, report_errors))
            except Exception as exc:
                self.results.put((callback, None, exc, report_errors))

    def poll(self):
        while True:
            try:
                callback, value, error, report_errors = self.results.get_nowait()
            except queue.Empty:
                break
            if self.closing:
                if not report_errors:
                    callback(value, error)
                    return
                continue
            if error and report_errors:
                self.status.set(f'BT 操作失败：{error}')
            callback(value, error)
        if self.tasks and not self.pending and not self.closing:
            keys = [(key, task['gid']) for key, task in self.tasks.items()
                    if task['state'] not in TERMINAL]
            if keys:
                self.pending = True
                self.submit(lambda: self.snapshot(keys), self.update_tasks)
        self.after(700, self.poll)

    def snapshot(self, keys):
        fields = ['status', 'followedBy', 'totalLength', 'completedLength',
                  'downloadSpeed', 'uploadSpeed', 'connections', 'numSeeders', 'bittorrent', 'errorMessage',
                  'files']
        results = []
        for key, gid in keys:
            previous_gid = gid
            info = self.engine.call('tellStatus', gid, fields)
            if info.get('followedBy'):
                gid = info['followedBy'][0]
                info = self.engine.call('tellStatus', gid, fields)
            results.append((key, previous_gid, gid, info))
        return results

    def browse(self):
        folder = filedialog.askdirectory(parent=self)
        if folder:
            self.folder.set(folder)

    def add_torrent(self):
        filename = filedialog.askopenfilename(parent=self, filetypes=[('BT 种子', '*.torrent')])
        if filename:
            self.add_import(Path(filename), metadata=False)

    def add_magnet(self):
        link = self.magnet.get().strip()
        try:
            uri = urlsplit(link)
            hashes = parse_qs(uri.query).get('xt', [])
            if uri.scheme != 'magnet' or not any(
                re.fullmatch(r'urn:btih:(?:[0-9a-f]{40}|[a-z2-7]{32})', value, re.I)
                for value in hashes
            ):
                raise ValueError('磁力链接缺少有效的 BT v1 哈希。请复制完整链接，或导入 .torrent 文件。')
        except ValueError as exc:
            self.status.set(str(exc))
            return
        self.add_import(link, metadata=True)

    def paused_torrent(self, encoded, options, expected_hash=None):
        try:
            gid = self.engine.call('addTorrent', encoded, [], {**options, 'pause': 'true'})
        except EngineError as exc:
            raise EngineError(f'aria2 无法解析这个种子。请确认文件完整，并且包含 BT v1 信息。\n\n引擎返回：{exc}') from exc
        try:
            info = self.engine.call('tellStatus', gid, ['status', 'files', 'errorMessage', 'infoHash'])
            if info['status'] != 'paused' or not info.get('files'):
                raise EngineError(info.get('errorMessage') or '种子中没有可供选择的文件')
            if expected_hash and info.get('infoHash', '').lower() != expected_hash.lower():
                raise EngineError('种子的 BT 哈希与选中的磁力任务不一致。请使用对应的 .torrent。')
            return gid, info['files']
        except Exception:
            self.discard_unstarted(gid)
            raise

    def discard_unstarted(self, gid):
        try:
            self.engine.call('forceRemove', gid)
        except (OSError, http.client.HTTPException, EngineError):
            pass

    def stop_task(self, gid):
        info = self.engine.call('tellStatus', gid, ['status', 'followedBy'])
        if info.get('followedBy'):
            self.engine.call('forceRemove', info['followedBy'][0])
        elif info['status'] not in TERMINAL:
            self.engine.call('forceRemove', gid)

    def supply_torrent(self):
        key, task = self.selected()
        if not task or task['busy']:
            return
        if not task['metadata']:
            self.status.set('请选择尚未取得文件列表的磁力任务。')
            return
        filename = filedialog.askopenfilename(parent=self, filetypes=[('BT 种子', '*.torrent')])
        if not filename or not task['metadata'] or key not in self.tasks:
            return
        try:
            proxy = http_proxy(self.proxy.get().strip())
        except ValueError as exc:
            messagebox.showerror('代理地址无效', str(exc), parent=self)
            return
        gid = task['gid']
        options = {**task['options'], 'http-proxy': proxy, 'https-proxy': proxy}
        if self.public_trackers.get():
            options['bt-tracker'] = PUBLIC_TRACKERS
        else:
            options.pop('bt-tracker', None)
        task['busy'] = True
        self.status.set('正在校验种子是否与磁力任务匹配…')

        def command():
            info = self.engine.call('tellStatus', gid, ['infoHash'])
            expected = info.get('infoHash')
            if not expected:
                raise EngineError('无法读取原磁力任务的 BT 哈希。')
            replacement, files = self.paused_torrent(read_torrent(Path(filename)), options, expected)
            try:
                self.stop_task(gid)
            except Exception:
                self.discard_unstarted(replacement)
                raise
            return replacement, files

        def finished(result, error):
            task['busy'] = False
            if error:
                messagebox.showerror('无法补充种子', str(error), parent=self)
                return
            replacement, files = result
            task.update(gid=replacement, files=files, metadata=False, state='paused',
                        startup_since=None, startup_timed_out=False,
                        options=options, name=Path(filename).stem)
            self.table.item(key, values=(task['name'], '待选文件', '—', '—', '—', '—'))
            self.status.set(f'种子已匹配，共 {len(files)} 个文件。请选择要下载的文件。')
            if self.winfo_viewable() and self.table.selection() == (key,):
                self.choose_files()

        self.submit(command, finished)

    def add_import(self, source, metadata):
        destination = self.folder.get().strip()
        if not destination:
            self.status.set('请选择保存位置。')
            return
        seed = self.seed.get()
        add_trackers = self.public_trackers.get()
        tracker_timeout = str(self.tracker_timeout)
        start_timeout = self.start_timeout
        try:
            proxy = http_proxy(self.proxy.get().strip())
        except ValueError as exc:
            messagebox.showerror('代理地址无效', str(exc), parent=self)
            return
        self.status.set('正在解析磁力链接…' if metadata else f'正在读取种子：{source.name}')
        if not metadata:
            self.torrent_button.state(['disabled'])

        def command():
            encoded = None if metadata else read_torrent(source)
            self.engine.start()
            base = Path(destination).expanduser().resolve()
            base.mkdir(parents=True, exist_ok=True)
            folder = Path(tempfile.mkdtemp(prefix='BT-', dir=base))
            options = bt_options(folder, seed)
            options.update({'http-proxy': proxy, 'https-proxy': proxy})
            options.update({'bt-tracker-connect-timeout': tracker_timeout,
                            'bt-tracker-timeout': tracker_timeout})
            if add_trackers:
                options['bt-tracker'] = PUBLIC_TRACKERS
            files = []
            try:
                if metadata:
                    options['pause-metadata'] = 'true'
                    gid = self.engine.call('addUri', [source], options)
                else:
                    gid, files = self.paused_torrent(encoded, options)
            except Exception:
                try:
                    folder.rmdir()
                except OSError:
                    pass
                raise
            return gid, folder, files, options

        def added(value, error):
            if not metadata:
                self.torrent_button.state(['!disabled'])
            if error:
                if not metadata:
                    messagebox.showerror('无法导入种子', str(error), parent=self)
                return
            gid, folder, files, options = value
            title = '磁力链接' if metadata else source.stem
            self.tasks[gid] = {'gid': gid, 'folder': folder, 'name': title,
                               'metadata': metadata, 'configured': False,
                               'state': 'waiting' if metadata else 'paused',
                               'busy': False, 'files': files, 'options': options,
                               'start_timeout': start_timeout,
                               'metadata_since': time.monotonic()}
            label = '正在解析' if metadata else '待选文件'
            self.table.insert('', 'end', iid=gid, values=(title, label, '—', '—', '—', '—'))
            self.table.selection_set(gid)
            self.table.focus(gid)
            self.table.see(gid)
            self.status.set('已导入。磁力链接需等待节点返回文件列表。' if metadata else
                            f'种子已导入，共 {len(files)} 个文件。请确认要下载的文件。')
            if not metadata and self.winfo_viewable():
                self.choose_files()

        self.submit(command, added)

    def update_tasks(self, results, error):
        self.pending = False
        if error or self.closing:
            return
        for key, previous_gid, gid, info in results:
            task = self.tasks.get(key)
            if not task or task['busy'] or task['gid'] != previous_gid:
                continue
            metadata_ready = task['metadata'] and gid != task['gid']
            if metadata_ready:
                task['metadata'] = False
                task['startup_since'] = None
            task['gid'] = gid
            state = info['status']
            task['state'] = state
            if not task['metadata']:
                task['files'] = info.get('files', [])
            name = (info.get('bittorrent') or {}).get('info', {}).get('name')
            if name:
                task['name'] = name
            total = int(info.get('totalLength', 0))
            done = int(info.get('completedLength', 0))
            peers = int(info.get('connections', 0))
            seeders = int(info.get('numSeeders', 0))
            task['peak_connections'] = max(task.get('peak_connections', 0), peers)
            if state == 'active' and (task['metadata'] or not done):
                now = time.monotonic()
                if task.get('startup_since') is None:
                    task['startup_since'] = now
                if now - task['startup_since'] >= task['start_timeout']:
                    self.pause_on_start_timeout(key, task)
                    continue
            else:
                task['startup_since'] = None
            percent = f'{min(100, 100 * done / total):.1f}%' if total else '—'
            label = {'active': '下载中', 'waiting': '排队中', 'paused': '已暂停',
                     'complete': '完成', 'error': '下载失败', 'removed': '已移除'}[state]
            if state == 'active' and task['metadata']:
                elapsed = int(time.monotonic() - task['metadata_since'])
                label = f'{"获取元数据" if peers else "寻找节点"} · {elapsed} 秒'
                if self.table.selection() == (key,):
                    message = (f'连接数 {peers}，做种者 {seeders}，正在等待文件列表。' if peers
                               else '连接数和做种者均为 0，正在通过 Tracker 和 DHT 搜索。')
                    if elapsed >= 60:
                        message += ' 如果已有对应的 .torrent，可以点击「补充种子…」。'
                    self.status.set(message)
            elif state == 'active' and total and done >= total:
                label = '做种中'
            elif state == 'active' and not peers:
                label = '等待节点'
            elif state == 'active' and not done:
                label = '等待文件数据'
            elif state == 'paused' and not task['configured'] and not task['metadata']:
                label = '待选文件'
            if state == 'paused' and task.get('startup_timed_out'):
                label = '启动超时'
            self.table.item(key, values=(task['name'], label, percent,
                            sizes(info.get('downloadSpeed', 0)) + '/s',
                            sizes(info.get('uploadSpeed', 0)) + '/s',
                            f'{peers} / {seeders}'))
            if state == 'error':
                self.status.set(f"{task['name']} 下载失败：{info.get('errorMessage', '未知原因')}")
            if metadata_ready and state == 'paused' and task['files']:
                self.status.set(f'磁力解析完成，共 {len(task["files"])} 个文件。请选择要下载的文件。')
                if self.winfo_viewable() and self.files_dialog is None and self.table.selection() == (key,):
                    self.choose_files()

    def selected(self):
        keys = self.table.selection()
        if not keys:
            self.status.set('请先选中一项 BT 任务。')
            return None, None
        return keys[0], self.tasks[keys[0]]

    def choose_files(self):
        if self.files_dialog is not None:
            self.files_dialog.lift()
            return
        key, task = self.selected()
        if not task or task['busy']:
            return
        if task['state'] != 'paused' or not task['files'] or task['configured']:
            self.status.set('只有已解析且尚未开始的任务可以选择文件。')
            return
        folder = task['folder'].resolve()
        files = task['files']
        paths = task.get('original_paths')
        try:
            if paths is None:
                paths = {}
                for item in files:
                    path = Path(item['path']).relative_to(folder)
                    if (not path.parts or any(is_reserved_name(part) for part in path.parts)
                            or not (folder / path).resolve().is_relative_to(folder)):
                        raise ValueError('invalid torrent path')
                    paths[item['index']] = path
                task['original_paths'] = paths
        except (ValueError, OSError):
            message = '种子含有无效的 Windows 文件名或超出保存目录的路径，无法开始下载。'
            self.status.set(message)
            messagebox.showerror('无法使用种子路径', message, parent=self)
            return
        dialog = tk.Toplevel(self)
        self.files_dialog = dialog
        dialog.bind('<Destroy>', lambda event: self.clear_files_dialog(event, dialog))
        dialog.title('选择文件与保存名')
        dialog.geometry('780x460')
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        layout = ttk.Frame(dialog, padding=12)
        layout.pack(fill='both', expand=True)
        ttk.Label(layout, text='Ctrl 或 Shift 多选文件。双击「保存名」可改名，扩展名和所在子目录会保留。').pack(anchor='w')
        files_box = ttk.Frame(layout)
        files_box.pack(fill='both', expand=True, pady=8)
        listing = ttk.Treeview(files_box, show='headings', columns=('path', 'name', 'size'),
                               selectmode='extended')
        listing.heading('path', text='文件')
        listing.heading('name', text='保存名')
        listing.heading('size', text='大小')
        listing.column('path', width=380)
        listing.column('name', width=235)
        listing.column('size', width=110, stretch=False)
        scroll = ttk.Scrollbar(files_box, command=listing.yview)
        listing.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        listing.pack(side='left', fill='both', expand=True)
        names = task.setdefault('save_names', {})
        for item in files:
            index = item['index']
            path = paths[index]
            name = names.get(index)
            listing.insert('', 'end', iid=index,
                           values=(str(path), name + path.suffix if name else '原文件名', sizes(item['length'])))
        listing.selection_set(listing.get_children())
        listing.focus(listing.get_children()[0])
        listing.focus_set()
        actions = ttk.Frame(layout)
        actions.pack(fill='x')

        def edit_name(index):
            if not index or task['busy']:
                return
            path = paths[index]
            try:
                value = simpledialog.askstring(
                    '保存名', f'{path.name}\n输入文件主名，留空恢复原文件名。',
                    initialvalue=names.get(index, ''), parent=dialog)
            finally:
                if dialog.winfo_exists():
                    dialog.grab_set()
            if value is not None:
                try:
                    name = validate_save_name(value)
                except ValueError as exc:
                    messagebox.showerror('保存名无效', str(exc), parent=dialog)
                    return
                names[index] = name
                listing.set(index, 'name', name + path.suffix if name else '原文件名')
            return 'break'

        def double_click(event):
            if listing.identify_column(event.x) == '#2':
                return edit_name(listing.identify_row(event.y))

        listing.bind('<Double-1>', double_click)
        listing.bind('<F2>', lambda _: edit_name(listing.focus()))

        def start():
            if task['busy']:
                return
            selected = listing.selection()
            if not selected:
                messagebox.showinfo('选择文件', '至少选择一个文件。', parent=dialog)
                return
            try:
                targets = bt_output_paths(folder, paths, names)
            except (ValueError, OSError, RuntimeError) as exc:
                messagebox.showerror('保存路径不可用', str(exc), parent=dialog)
                return
            gid = task['gid']
            index_overrides = task.setdefault('index_overrides', set())
            index_overrides.update(index for index in paths if str(paths[index]) != str(targets[index]))
            options = {'select-file': ','.join(selected)}
            if index_overrides:
                options['index-out'] = [f'{index}={targets[index].as_posix()}'
                                        for index in paths if index in index_overrides]

            def command():
                self.engine.call('changeOption', gid, options)
                self.engine.call('unpause', gid)

            def started():
                task.update(configured=True, state='waiting')
                if dialog.winfo_exists():
                    dialog.destroy()

            self.task_command(task, command, started)

        ttk.Button(actions, text='全部选中', command=lambda: listing.selection_set(listing.get_children())).pack(side='left')
        ttk.Button(actions, text='修改保存名…', command=lambda: edit_name(listing.focus())).pack(side='left', padx=8)
        ttk.Button(actions, text='开始下载', command=start).pack(side='right')
        ttk.Button(actions, text='取消', command=dialog.destroy).pack(side='right', padx=8)

    def clear_files_dialog(self, event, dialog):
        if event.widget is dialog:
            self.files_dialog = None

    def task_command(self, task, command, success):
        task['busy'] = True

        def finished(value, error):
            task['busy'] = False
            if not error:
                success()

        self.submit(command, finished)

    def pause_on_start_timeout(self, key, task):
        gid = task['gid']

        def paused():
            task.update(state='paused', startup_since=None, startup_timed_out=True)
            self.table.set(key, 'status', '启动超时')
            phase = '未取得元数据' if task['metadata'] else '未收到文件数据'
            peak = task.get('peak_connections', 0)
            self.status.set(f'{task["start_timeout"]} 秒内{phase}，已暂停。本轮连接数最高 {peak}。可点击「继续」重试。')

        self.task_command(task, lambda: self.engine.call('forcePause', gid), paused)

    def pause(self):
        _, task = self.selected()
        if task and not task['busy'] and task['state'] in ('active', 'waiting'):
            gid = task['gid']
            self.task_command(task, lambda: self.engine.call('forcePause', gid),
                              lambda: task.update(state='paused', startup_since=None))

    def resume(self):
        _, task = self.selected()
        if task and not task['busy'] and task['state'] == 'paused':
            if not task['configured'] and not task['metadata']:
                self.choose_files()
                return
            gid = task['gid']
            tracker = PUBLIC_TRACKERS if self.public_trackers.get() else ''

            def retry():
                self.engine.call('changeOption', gid, {'bt-tracker': tracker})
                self.engine.call('unpause', gid)

            self.task_command(task, retry,
                              lambda: task.update(state='waiting', startup_since=None, startup_timed_out=False,
                                                  metadata_since=time.monotonic(), peak_connections=0))

    def remove(self):
        key, task = self.selected()
        if not task or task['busy']:
            return

        def removed():
            self.tasks.pop(key)
            self.table.delete(key)
            self.status.set('任务已移除，下载文件已保留。')

        if task['state'] in TERMINAL:
            removed()
        else:
            gid = task['gid']

            self.task_command(task, lambda: self.stop_task(gid), removed)

    def open_folder(self):
        _, task = self.selected()
        if task:
            try:
                os.startfile(task['folder'])
            except OSError as exc:
                self.status.set(f'无法打开任务目录：{exc}')

    def diagnose(self):
        _, task = self.selected()
        if not task:
            return
        if task['state'] != 'active':
            messagebox.showinfo('BT 诊断', '任务正在运行时才能查询实时节点。请开始或继续下载后重试。', parent=self)
            return
        gid = task['gid']
        name = task['name']

        def shown(peers, error):
            if error:
                messagebox.showerror('BT 诊断', str(error), parent=self)
                return
            seeders = sum(peer.get('seeder') == 'true' for peer in peers)
            choking = sum(peer.get('peerChoking') == 'true' for peer in peers)
            speed = sum(int(peer.get('downloadSpeed', 0)) for peer in peers)
            summary = (f'{name}\n\n'
                       f'节点列表  {len(peers)} 个\n'
                       f'其中做种者  {seeders} 个\n'
                       f'对端暂不允许请求（choke）  {choking} 个\n'
                       f'节点合计下载速度  {sizes(speed)}/s')
            messagebox.showinfo('BT 诊断', summary, parent=self)

        self.submit(lambda: self.engine.call('getPeers', gid), shown)

    def confirm_close(self):
        return self.closing or not any(t['state'] not in TERMINAL for t in self.tasks.values()) or messagebox.askyesno(
            '退出程序', '退出将停止 BT 任务并保留下载文件。确定退出？', parent=self)

    def close(self, destroy):
        if self.closing:
            return
        self.closing = True
        if not self.worker:
            destroy()
            return
        self.status.set('正在停止 BT 下载服务…')
        self.submit(self.engine.close, lambda *_: destroy(), report_errors=False)
        self.commands.put(None)
