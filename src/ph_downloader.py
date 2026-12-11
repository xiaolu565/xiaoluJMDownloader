"""Pornhub metadata adapter and queued media downloads."""
import queue
import re
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from preferences import normalize_proxy, validate_save_name


class VideoCancelled(RuntimeError):
    pass


def video_url(value):
    value = value.strip()
    if re.fullmatch(r'(?:ph)?[0-9a-fA-F]{8,64}', value):
        key = value
    else:
        parsed = urlsplit(value)
        host = (parsed.hostname or '').lower()
        if (parsed.scheme not in ('http', 'https') or
                not (host == 'pornhub.com' or host.endswith('.pornhub.com')) or
                parsed.username or parsed.password or parsed.port not in (None, 80, 443)):
            raise ValueError('请输入 Pornhub 视频链接或 viewkey。')
        key = parse_qs(parsed.query).get('viewkey', [''])[0]
        if not re.fullmatch(r'(?:ph)?[0-9a-fA-F]{8,64}', key):
            raise ValueError('链接中缺少有效的 viewkey。')
    return key, 'https://www.pornhub.com/view_video.php?viewkey=' + key


def get_details(value, proxy='', timeout=30):
    from pornhub_api import PornhubApi
    from pornhub_api.backends.requests import RequestsBackend
    import requests

    key, _ = video_url(value)

    class ConfiguredBackend(RequestsBackend):
        def _make_request(self, method, url, **kwargs):
            with requests.Session() as session:
                session.trust_env = False
                response = session.request(method, url, timeout=timeout,
                                           proxies={'http': proxy, 'https': proxy} if proxy else {},
                                           **kwargs)
                response.raise_for_status()
                return response.json()

    result = PornhubApi(backend=ConfiguredBackend()).video.get_by_id(key)
    video = result
    return f'{getattr(video, "title", key)}\nID  {key}\n时长  {getattr(video, "duration", "未知")}'


def download_video(value, folder, proxy, timeout, cancel, progress, *, save_name=''):
    import yt_dlp
    key, url = video_url(value)
    if cancel.is_set():
        raise VideoCancelled()
    name = validate_save_name(save_name) or key
    base = Path(folder).expanduser().resolve()
    base.mkdir(parents=True, exist_ok=True)
    destination = base / name
    try:
        destination.mkdir()
    except FileExistsError as exc:
        raise FileExistsError(f'“{name}”的保存目标已存在，请修改保存名或位置。') from exc

    class QuietLogger:
        def debug(self, message):
            pass

        def warning(self, message):
            pass

        def error(self, message):
            pass

    def hook(data):
        if cancel.is_set():
            raise VideoCancelled()
        if data['status'] == 'downloading':
            progress(data.get('downloaded_bytes', 0),
                     data.get('total_bytes') or data.get('total_bytes_estimate') or 0)

    options = {
        'proxy': proxy, 'socket_timeout': timeout, 'retries': 2,
        'fragment_retries': 2, 'noplaylist': True, 'quiet': True,
        'logger': QuietLogger(), 'progress_hooks': [hook],
        'format': 'best[ext=mp4]/best', 'hls_prefer_native': True,
        'outtmpl': str(destination / name).replace('%', '%%') + '.%(ext)s',
        'overwrites': False, 'windowsfilenames': True,
        'restrictfilenames': True, 'cachedir': False,
    }
    with yt_dlp.YoutubeDL(options) as downloader:
        downloader.extract_info(url, download=True)
    if cancel.is_set():
        raise VideoCancelled()
    files = [path for path in destination.iterdir()
             if path.is_file() and path.suffix.lower() in ('.mp4', '.webm', '.mkv', '.flv', '.mov')]
    if not files or not all(path.stat().st_size for path in files):
        raise RuntimeError('未生成完整视频文件。')
    return destination


class PornhubPage(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=20)
        self.links = tk.StringVar()
        self.folder = tk.StringVar()
        self.proxy = tk.StringVar()
        self.timeout = 30
        self.status = tk.StringVar(value='输入视频链接或 viewkey，多个任务用空格或换行分隔。')
        self.tasks = {}
        self.counter = 0
        self.running = False
        self.current = None
        self.editing_name = False
        self.querying = False
        self.events = queue.Queue()
        self.columnconfigure(1, weight=1)
        self.rowconfigure(5, weight=1)
        for row, label, value in [(0, '视频链接 / viewkey', self.links),
                                   (1, '保存位置', self.folder), (2, '代理地址', self.proxy)]:
            ttk.Label(self, text=label).grid(row=row, column=0, sticky='w', padx=(0, 12), pady=8)
            ttk.Entry(self, textvariable=value).grid(row=row, column=1, sticky='ew')
        ttk.Button(self, text='浏览…', command=self.browse).grid(row=1, column=2, padx=8)
        actions = ttk.Frame(self)
        actions.grid(row=3, column=0, columnspan=3, sticky='w', pady=12)
        for label, command in [('查询资料', self.query), ('添加到列表', self.add),
                               ('开始队列', self.start), ('暂停后续任务', self.pause),
                               ('中断当前任务', self.interrupt), ('移除选中任务', self.remove)]:
            ttk.Button(actions, text=label, command=command).pack(side='left', padx=(0, 7))
        ttk.Label(self, text='双击等待任务的「保存名」编辑，留空使用视频 ID。').grid(
            row=4, column=0, columnspan=3, sticky='w', pady=(0, 8))
        table_frame = ttk.Frame(self)
        table_frame.grid(row=5, column=0, columnspan=3, sticky='nsew')
        self.table = ttk.Treeview(table_frame, columns=('id', 'name', 'status', 'progress'),
                                  show='headings', selectmode='browse')
        for key, label, width in [('id', '视频 ID', 230), ('name', '保存名', 230),
                                  ('status', '状态', 200), ('progress', '进度', 150)]:
            self.table.heading(key, text=label)
            self.table.column(key, width=width)
        scroll = ttk.Scrollbar(table_frame, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.table.pack(side='left', fill='both', expand=True)
        self.table.bind('<Double-1>', self.edit_save_name)
        self.table.bind('<F2>', self.edit_save_name)
        ttk.Label(self, textvariable=self.status, wraplength=850).grid(
            row=6, column=0, columnspan=3, sticky='w', pady=12)
        self.after(100, self.poll)

    def browse(self):
        folder = filedialog.askdirectory(parent=self)
        if folder:
            self.folder.set(folder)

    def inputs(self):
        proxy = normalize_proxy(self.proxy.get(), ('http', 'https', 'socks5', 'socks5h'))
        values = self.links.get().split()
        if not values:
            raise ValueError('请先填写视频链接或 viewkey。')
        return list(dict.fromkeys(video_url(value)[1] for value in values)), proxy

    def query(self):
        if self.querying:
            return
        try:
            urls, proxy = self.inputs()
            if len(urls) != 1:
                raise ValueError('查询资料时请只输入一个链接。')
        except ValueError as exc:
            messagebox.showerror('检查输入', str(exc), parent=self)
            return
        self.querying = True
        timeout = self.timeout
        self.status.set('正在查询资料…')

        def work():
            try:
                self.events.put(('details', None, get_details(urls[0], proxy, timeout)))
            except Exception as exc:
                self.events.put(('query_error', None, type(exc).__name__))
        threading.Thread(target=work, daemon=True).start()

    def add(self):
        try:
            urls, proxy = self.inputs()
            if not self.folder.get().strip():
                raise ValueError('请选择保存位置。')
            folder = str(Path(self.folder.get()).expanduser().resolve())
        except ValueError as exc:
            messagebox.showerror('检查输入', str(exc), parent=self)
            return
        for url in urls:
            key, _ = video_url(url)
            if any(task['id'] == key and task['folder'] == folder for task in self.tasks.values()):
                continue
            self.counter += 1
            identifier = str(self.counter)
            self.tasks[identifier] = dict(id=key, url=url, folder=folder, proxy=proxy,
                                          timeout=self.timeout, state='waiting', save_name='')
            self.table.insert('', 'end', iid=identifier, values=(key, f'{key}（默认）', '等待中', '—'))
        self.links.set('')
        if self.running:
            self.next_task()

    def edit_save_name(self, event):
        if event.keysym == 'F2':
            identifier = self.table.focus()
        elif self.table.identify_column(event.x) == '#2':
            identifier = self.table.identify_row(event.y)
        else:
            return
        task = self.tasks.get(identifier)
        if self.editing_name or not task or task['state'] != 'waiting':
            return
        self.editing_name = True
        try:
            value = simpledialog.askstring('保存名', '输入文件主名，扩展名自动添加。留空使用视频 ID。',
                                           initialvalue=task['save_name'], parent=self)
            if value is not None:
                name = validate_save_name(value)
                task['save_name'] = name
                self.table.set(identifier, 'name', name or f"{task['id']}（默认）")
        except ValueError as exc:
            messagebox.showerror('保存名无效', str(exc), parent=self)
        finally:
            self.editing_name = False
            self.next_task()
        return 'break'

    def start(self):
        self.running = True
        self.next_task()

    def pause(self):
        self.running = False
        self.status.set('后续任务已暂停，当前任务继续。')

    def interrupt(self):
        if self.current is not None and messagebox.askyesno(
                '确认中断', '中断当前下载并暂停后续队列？已下载的部分文件会保留。',
                default='no', parent=self):
            self.running = False
            self.cancel.set()
            self.status.set('正在中断，等待当前请求返回或超时。')

    def remove(self):
        for identifier in self.table.selection():
            if identifier != self.current:
                self.tasks.pop(identifier)
                self.table.delete(identifier)

    def next_task(self):
        if self.current is not None or not self.running or self.editing_name:
            return
        identifier = next((key for key, task in self.tasks.items() if task['state'] == 'waiting'), None)
        if identifier is None:
            self.status.set('队列已完成。')
            return
        self.current = identifier
        self.cancel = threading.Event()
        cancel = self.cancel
        task = self.tasks[identifier]
        task['state'] = 'active'
        self.table.set(identifier, 'status', '解析并下载中')

        def work():
            try:
                path = download_video(task['url'], task['folder'], task['proxy'], task['timeout'],
                                      cancel, lambda *args: self.events.put(('progress', identifier, args)),
                                      save_name=task['save_name'])
                self.events.put(('done', identifier, str(path)))
            except Exception as exc:
                if cancel.is_set():
                    self.events.put(('cancelled', identifier, '已中断，部分文件保留。'))
                else:
                    message = str(exc) if isinstance(exc, FileExistsError) else (
                        f'{type(exc).__name__}，请检查代理、链接可用性和保存位置。')
                    self.events.put(('error', identifier, message))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        while True:
            try:
                kind, identifier, data = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == 'details':
                self.querying = False
                messagebox.showinfo('视频资料', data, parent=self)
                self.status.set('查询完成。')
            elif kind == 'query_error':
                self.querying = False
                self.status.set(f'资料接口查询失败（{data}）。可直接加入下载队列尝试。')
            elif kind == 'progress':
                done, total = data
                text = f'{min(100, done / total * 100):.1f}%' if total else f'{done / 1048576:.1f} MiB'
                self.table.set(identifier, 'progress', text)
            else:
                self.tasks[identifier]['state'] = kind
                self.table.set(identifier, 'status', {'done': '完成', 'error': '失败', 'cancelled': '已中断'}[kind])
                if kind == 'done':
                    self.table.set(identifier, 'progress', '100%')
                self.status.set(data)
                self.current = None
                self.next_task()
        self.after(100, self.poll)
