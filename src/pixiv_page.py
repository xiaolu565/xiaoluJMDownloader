"""Pixiv artwork discovery, preview and download queue."""
import os
import queue
import re
import threading
import tkinter as tk
import webbrowser
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import ImageTk

from pixiv_client import (Artwork, Connection, DownloadCancelled, PixivAccount,
                          PixivAuthRequired, PixivClient, PixivFailure,
                          pixiv_authorization_code, pixiv_id, pixiv_login, selected_pages)
from preferences import normalize_proxy, validate_save_name


RANKINGS = {'日榜': 'day', '周榜': 'week', '月榜': 'month', '漫画日榜': 'day_manga'}
MODES = ('作品链接', '画师作品', '收藏', '标签搜索', '排行榜')
TYPES = {'illust': '插画', 'manga': '漫画', 'ugoira': '动图（仅预览）'}
PROXY_SCHEMES = ('http', 'https', 'socks5', 'socks5h')


@dataclass
class Task:
    artwork: Artwork
    folder: Path
    connection: Connection
    save_name: str = ''
    pages: str = ''
    state: str = 'waiting'


def table_in(parent, columns, *, preview=False, height=5):
    frame = ttk.Frame(parent)
    frame.pack(fill='both', expand=True)
    table = ttk.Treeview(frame, columns=[name for name, _, _ in columns],
                         show='tree headings' if preview else 'headings', height=height, selectmode='browse')
    if preview:
        table.heading('#0', text='勾选')
        table.column('#0', width=55, stretch=False, anchor='center')
    for name, label, width in columns:
        table.heading(name, text=label)
        table.column(name, width=width, stretch=name in ('title', 'name'))
    scroll = ttk.Scrollbar(frame, orient='vertical', command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    table.pack(side='left', fill='both', expand=True)
    scroll.pack(side='right', fill='y')
    return table


class PixivLoginDialog(simpledialog.Dialog):
    def __init__(self, parent, url):
        self.url = url
        super().__init__(parent, 'Pixiv 网页登录')

    def body(self, parent):
        instructions = (
            '1. 在打开的 Pixiv 网页按 F12，切到「网络 / Network」，勾选「保留日志 / Preserve log」。\n'
            '2. 在网页完成登录。在网络面板搜索 callback，右键该请求并复制请求网址。\n'
            '3. 尽快将网址或其中的 code 粘贴到下方，点击「兑换授权」。'
        )
        ttk.Label(parent, text=instructions, justify='left', wraplength=540).pack(anchor='w', padx=8, pady=8)
        self.launch_status = tk.StringVar(master=self)
        ttk.Button(parent, text='重新打开登录页', command=self.open_login).pack(anchor='w', padx=8)
        ttk.Label(parent, textvariable=self.launch_status, wraplength=540).pack(anchor='w', padx=8, pady=(4, 0))
        self.link = ttk.Entry(parent, width=60)
        self.link.insert(0, self.url)
        self.link.configure(state='readonly')
        self.code = ttk.Entry(parent, width=60, show='*')
        self.code.pack(fill='x', padx=8, pady=8)
        self.after_idle(self.open_login)
        return self.code

    def open_login(self):
        try:
            opened = webbrowser.open(self.url)
        except (webbrowser.Error, OSError):
            opened = False
        if not opened:
            self.launch_status.set('请复制下方的 Pixiv 登录网址，在浏览器中打开。')
            self.link.pack(before=self.code, fill='x', padx=8, pady=(4, 0))
        else:
            self.launch_status.set('登录完成后，返回这里粘贴回调链接。')
            self.link.pack_forget()

    def buttonbox(self):
        row = ttk.Frame(self)
        row.pack(pady=(0, 10))
        ttk.Button(row, text='兑换授权', command=self.ok).pack(side='left', padx=4)
        ttk.Button(row, text='取消', command=self.cancel).pack(side='left', padx=4)
        self.bind('<Return>', self.ok)
        self.bind('<Escape>', self.cancel)

    def validate(self):
        try:
            self.result = pixiv_authorization_code(self.code.get())
        except ValueError as exc:
            self.launch_status.set(str(exc))
            return False
        return True


class PixivPage(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=14)
        self.account = PixivAccount()
        self.auth_status = tk.StringVar(value='Pixiv 未授权')
        self.folder = tk.StringVar()
        self.proxy = tk.StringVar()
        self.timeout = 30
        self.mode = tk.StringVar(value=MODES[0])
        self.query = tk.StringVar()
        self.query_label = tk.StringVar()
        self.option = tk.StringVar()
        self.results = {}
        self.checked = set()
        self.tasks = {}
        self.cursor = {}
        self.last_query = None
        self.searching = False
        self.authorizing = False
        self.running = False
        self.editing = False
        self.confirming = False
        self.current = None
        self.events = queue.Queue()
        self.preview_after = None
        self.preview_pending = False
        self.preview_image = None
        self.result_status = tk.StringVar()
        self.queue_status = tk.StringVar()

        settings = ttk.Frame(self)
        settings.pack(fill='x', pady=(0, 6))
        settings.columnconfigure(1, weight=1)
        ttk.Label(settings, text='保存位置').grid(row=0, column=0, sticky='w', padx=(0, 8))
        ttk.Entry(settings, textvariable=self.folder).grid(row=0, column=1, sticky='ew')
        ttk.Button(settings, text='浏览…', command=self.browse).grid(row=0, column=2, padx=5)
        ttk.Label(settings, text='代理').grid(row=0, column=3, padx=(6, 4))
        ttk.Entry(settings, textvariable=self.proxy, width=22).grid(row=0, column=4, sticky='ew')
        ttk.Button(settings, text='网页登录…', command=self.browser_login).grid(row=0, column=5, padx=(8, 0))
        ttk.Button(settings, text='导入授权…', command=self.authorize).grid(row=0, column=6, padx=(5, 0))
        ttk.Label(settings, textvariable=self.auth_status).grid(row=1, column=1, sticky='w', pady=(3, 0))
        self.copy_token_button = ttk.Button(settings, text='复制刷新令牌…', command=self.copy_token, state='disabled')
        self.copy_token_button.grid(row=1, column=5, columnspan=2, sticky='e', pady=(3, 0))

        form = ttk.Frame(self)
        form.pack(fill='x', pady=(0, 6))
        form.columnconfigure(2, weight=1)
        mode = ttk.Combobox(form, textvariable=self.mode, values=MODES, state='readonly', width=11)
        mode.grid(row=0, column=0, padx=(0, 8))
        mode.bind('<<ComboboxSelected>>', self.change_mode)
        ttk.Label(form, textvariable=self.query_label).grid(row=0, column=1, sticky='w', padx=(0, 5))
        entry = ttk.Entry(form, textvariable=self.query)
        entry.grid(row=0, column=2, sticky='ew')
        entry.bind('<Return>', lambda _: self.search())
        self.options = ttk.Combobox(form, textvariable=self.option, state='readonly', width=11)
        self.options.grid(row=0, column=3, padx=(6, 0))
        self.search_button = ttk.Button(form, text='加载作品', command=self.search)
        self.search_button.grid(row=0, column=4, padx=(8, 0))

        panes = ttk.Panedwindow(self, orient='vertical')
        panes.pack(fill='both', expand=True)
        results = ttk.Frame(panes)
        downloads = ttk.Frame(panes)
        panes.add(results, weight=3)
        panes.add(downloads, weight=2)

        self.result_actions = ttk.Frame(results)
        self.result_actions.pack(fill='x', pady=(0, 4))
        for label, command in (('勾选已载入', self.check_all), ('清除勾选', self.clear_checked),
                               ('加入队列', self.add_checked)):
            ttk.Button(self.result_actions, text=label, command=command).pack(side='left', padx=(0, 5))
        self.more_button = ttk.Button(self.result_actions, text='加载更多', command=lambda: self.search(append=True))
        self.more_button.pack(side='left')
        ttk.Label(results, textvariable=self.result_status, wraplength=840).pack(anchor='w', pady=(0, 3))
        result_body = ttk.Frame(results)
        result_body.pack(fill='both', expand=True)
        preview = ttk.Frame(result_body, width=228, height=190)
        preview.pack(side='right', fill='y', padx=(8, 0))
        preview.pack_propagate(False)
        self.preview_label = ttk.Label(preview, text='选中作品查看缩略图', anchor='center')
        self.preview_label.pack(fill='both', expand=True)
        self.open_work_button = ttk.Button(preview, text='打开作品页面', command=self.open_work, state='disabled')
        self.open_work_button.pack(fill='x')
        result_table = ttk.Frame(result_body)
        result_table.pack(side='left', fill='both', expand=True)
        self.results_table = table_in(result_table, (
            ('id', 'ID', 115), ('title', '标题', 240), ('author', '作者', 125),
            ('type', '类型', 94), ('count', '页数', 43)), preview=True, height=6)
        self.results_table.bind('<Button-1>', self.toggle_checked_by_mouse)
        self.results_table.bind('<space>', self.toggle_focused)
        self.results_table.bind('<<TreeviewSelect>>', self.select_preview)

        controls = ttk.Frame(downloads)
        controls.pack(fill='x', pady=(7, 4))
        for label, command in (
                ('开始队列', self.start), ('暂停后续', self.pause), ('中断当前', self.interrupt),
                ('修改保存名…', self.edit_name), ('选页…', self.edit_pages),
                ('移除选中', self.remove), ('打开保存位置', self.open_folder)):
            ttk.Button(controls, text=label, command=command).pack(side='left', padx=(0, 5))
        ttk.Label(downloads, textvariable=self.queue_status, wraplength=840).pack(anchor='w', pady=(0, 3))
        self.download_table = table_in(downloads, (
            ('id', 'ID', 100), ('title', '标题', 225), ('name', '保存名', 145),
            ('pages', '下载页码', 75), ('progress', '进度', 66), ('state', '状态', 190)))
        self.download_table.bind('<Double-1>', self.edit_queue_cell)
        self.download_table.bind('<F2>', lambda _: self.edit_name())
        self.change_mode()
        self.after(80, self.poll)

    def poll(self):
        while True:
            try:
                callback, args = self.events.get_nowait()
            except queue.Empty:
                break
            callback(*args)
        self.after(80, self.poll)

    def submit(self, function, callback):
        def work():
            try:
                result = function()
            except (PixivFailure, DownloadCancelled, FileExistsError, ValueError) as exc:
                self.events.put((callback, (None, exc)))
            except OSError as exc:
                self.events.put((callback, (None, PixivFailure(f'读取数据或写入文件失败（{type(exc).__name__}）。'))))
            except Exception as exc:
                self.events.put((callback, (None, PixivFailure(f'Pixiv 操作失败（{type(exc).__name__}）。'))))
            else:
                self.events.put((callback, (result, None)))
        threading.Thread(target=work, daemon=True).start()

    def connection(self):
        return Connection(normalize_proxy(self.proxy.get(), PROXY_SCHEMES), self.timeout)

    def browse(self):
        path = filedialog.askdirectory(parent=self)
        if path:
            self.folder.set(path)

    def auth_connection(self):
        if self.authorizing or self.searching or self.current is not None:
            self.result_status.set('请等待当前请求或下载结束后再更换授权。')
            return
        try:
            return self.connection()
        except ValueError as exc:
            self.result_status.set(str(exc))

    def authorize(self):
        connection = self.auth_connection()
        if connection is None:
            return
        token = simpledialog.askstring('Pixiv 授权', '粘贴 Pixiv refresh_token。授权在本次运行有效。',
                                       show='*', parent=self)
        if not token or not token.strip():
            return
        token = token.strip()
        self.submit_authorization(connection, lambda client: client.authorize(token))

    def browser_login(self):
        connection = self.auth_connection()
        if connection is None:
            return
        url, verifier = pixiv_login()
        dialog = PixivLoginDialog(self, url)
        code = dialog.result
        if code:
            self.submit_authorization(connection, lambda client: client.exchange_login(code, verifier))

    def submit_authorization(self, connection, authorize):
        self.authorizing = True
        self.copy_token_button.state(['disabled'])
        self.result_status.set('正在验证 Pixiv 授权…')
        account = PixivAccount()

        def connect():
            with PixivClient(account, connection) as client:
                return authorize(client)

        def completed(user, error):
            self.authorizing = False
            if error:
                if self.account.user_id:
                    self.copy_token_button.state(['!disabled'])
                self.result_status.set(str(error))
                return
            self.account = account
            self.auth_status.set(f'Pixiv 已授权 · 用户 {user}')
            self.copy_token_button.state(['!disabled'])
            self.clear_results()
            self.result_status.set('授权成功，可以加载作品。')

        self.submit(connect, completed)

    def copy_token(self):
        if self.authorizing or not self.account.user_id:
            return
        if not messagebox.askyesno('复制刷新令牌', '刷新令牌可以用于登录 Pixiv。确定复制到剪贴板吗？',
                                   default='no', parent=self):
            return
        token = self.account.refresh_token()
        if token:
            self.clipboard_clear()
            self.clipboard_append(token)
            self.result_status.set('刷新令牌已复制。请妥善保管。')

    def change_mode(self, _=None):
        mode = self.mode.get()
        self.query.set('')
        labels = ('作品链接 / ID', '画师主页 / 用户 ID', '用户主页 / 收藏链接', '标签', '日期（可选）')
        self.query_label.set(labels[MODES.index(mode)])
        options = {
            '画师作品': ('插画', '漫画'),
            '收藏': ('公开收藏', '我的私密收藏'),
            '标签搜索': ('标签完全一致', '标签部分一致'),
            '排行榜': tuple(RANKINGS),
        }.get(mode)
        if options:
            self.options.configure(values=options)
            self.option.set(options[0])
            self.options.grid()
        else:
            self.options.grid_remove()
        self.clear_results()
        descriptions = (
            '可粘贴单个作品链接，多个链接或 ID 用空格或逗号分隔。',
            '粘贴画师主页，选插画或漫画。点击勾选栏选择作品。',
            '留空载入自己的收藏，或粘贴用户主页载入对方的公开收藏。',
            '输入标签后勾选搜索结果。', '可直接查看榜单，或填写日期 YYYY-MM-DD。')
        self.result_status.set(descriptions[MODES.index(mode)])

    def clear_results(self):
        self.last_query = None
        self.cursor = {}
        self.results.clear()
        self.checked.clear()
        self.results_table.delete(*self.results_table.get_children())
        self.update_more()
        self.show_preview(None, '选中作品查看缩略图')
        self.open_work_button.state(['disabled'])

    def update_more(self):
        self.more_button.configure(state='normal' if self.cursor and not self.searching else 'disabled')

    def search_query(self):
        mode, value, option = self.mode.get(), self.query.get().strip(), self.option.get()
        if mode == '作品链接':
            identifiers = re.split(r'[\s,，;；]+', value)
            return 'details', {'ids': tuple(dict.fromkeys(pixiv_id(item, 'artworks') for item in identifiers))}
        if mode == '画师作品':
            return 'user_illusts', {'user_id': pixiv_id(value, 'users'),
                                    'type': 'manga' if option == '漫画' else 'illust'}
        if mode == '收藏':
            private = option == '我的私密收藏'
            identifier = pixiv_id(value, 'users') if value else ''
            if private and identifier and identifier != self.account.user_id:
                raise ValueError('我的私密收藏请留空，或输入当前授权账号的用户 ID。')
            return 'user_bookmarks_illust', {'user_id': identifier, 'restrict': 'private' if private else 'public'}
        if mode == '标签搜索':
            tag = value.removeprefix('#').strip()
            if not tag:
                raise ValueError('请输入要搜索的标签。')
            return 'search_illust', {'word': tag, 'search_target':
                                     'exact_match_for_tags' if option == '标签完全一致' else 'partial_match_for_tags'}
        if value and (not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value) or not valid_date(value)):
            raise ValueError('榜单日期请使用 YYYY-MM-DD。')
        return 'illust_ranking', {'mode': RANKINGS[option], 'date': value or None}

    def search(self, append=False):
        if self.searching or self.authorizing:
            return
        if not self.account.user_id:
            self.result_status.set('请先点击「网页登录…」或「导入授权…」。')
            return
        try:
            if append:
                if not self.cursor:
                    return
                query = self.last_query
            else:
                method, params = self.search_query()
                connection = self.connection()
                self.clear_results()
                query = (method, params, connection)
                self.last_query = query
        except ValueError as exc:
            self.result_status.set(str(exc))
            return
        method, params, connection = query
        account, cursor = self.account, self.cursor
        self.searching = True
        self.search_button.state(['disabled'])
        self.update_more()
        self.result_status.set('正在加载作品…')

        def load():
            with PixivClient(account, connection) as client:
                if method != 'details':
                    works, next_cursor = client.listing(method, params, cursor)
                    return works, next_cursor, None
                works, errors = [], []
                for identifier in params['ids']:
                    try:
                        works.append(Artwork.from_api(client.detail(identifier)))
                    except PixivAuthRequired:
                        raise
                    except PixivFailure as exc:
                        errors.append(f'{identifier} · {exc}')
                if errors and not works:
                    raise PixivFailure(errors[0])
                return works, {}, f'{len(errors)} 项加载失败，首项 {errors[0]}' if errors else None

        def completed(result, error):
            self.searching = False
            self.search_button.state(['!disabled'])
            if self.last_query is not query:
                return
            if error:
                self.result_status.set(str(error))
                self.update_more()
                return
            works, self.cursor, note = result
            for artwork in works:
                if artwork.identifier in self.results:
                    continue
                self.results[artwork.identifier] = artwork
                self.results_table.insert('', 'end', iid=artwork.identifier,
                                          text='□' if artwork.is_downloadable else '—',
                                          values=(artwork.identifier, artwork.title, artwork.author,
                                                  TYPES.get(artwork.kind, artwork.kind), artwork.pages))
            if method == 'details' and len(self.results) == 1:
                self.check_all()
            first = next(iter(self.results), '')
            if first and not self.results_table.selection():
                self.results_table.selection_set(first)
                self.results_table.focus(first)
            self.update_more()
            self.show_result_count()
            if note:
                self.result_status.set(f'{self.result_status.get()}。{note}')

        self.submit(load, completed)

    def show_result_count(self):
        self.result_status.set(f'已载入 {len(self.results)} 件作品，已勾选 {len(self.checked)} 件。'
                               if self.results else '当前没有可显示的作品。')

    def toggle_checked_by_mouse(self, event):
        if self.results_table.identify_region(event.x, event.y) == 'tree':
            identifier = self.results_table.identify_row(event.y)
            if identifier:
                self.results_table.selection_set(identifier)
                self.results_table.focus(identifier)
                return self.toggle_checked(identifier)

    def toggle_focused(self, _):
        return self.toggle_checked(self.results_table.focus())

    def toggle_checked(self, identifier):
        artwork = self.results.get(identifier)
        if artwork and artwork.is_downloadable:
            if identifier in self.checked:
                self.checked.remove(identifier)
            else:
                self.checked.add(identifier)
            self.results_table.item(identifier, text='☑' if identifier in self.checked else '□')
            self.show_result_count()
        return 'break'

    def check_all(self):
        for artwork in self.results.values():
            if artwork.is_downloadable:
                self.checked.add(artwork.identifier)
                self.results_table.item(artwork.identifier, text='☑')
        self.show_result_count()

    def clear_checked(self):
        for identifier in self.checked:
            self.results_table.item(identifier, text='□')
        self.checked.clear()
        self.show_result_count()

    def active_preview(self):
        return next(iter(self.results_table.selection()), '')

    def select_preview(self, _=None):
        if self.preview_after is not None:
            self.after_cancel(self.preview_after)
        self.preview_after = self.after(160, self.load_preview)

    def show_preview(self, image, text=''):
        self.preview_image = ImageTk.PhotoImage(image, master=self) if image is not None else None
        self.preview_label.configure(image=self.preview_image or '', text=text)

    def load_preview(self):
        self.preview_after = None
        artwork = self.results.get(self.active_preview())
        self.open_work_button.configure(state='normal' if artwork else 'disabled')
        if not artwork or not artwork.preview:
            self.show_preview(None, '没有缩略图' if artwork else '选中作品查看缩略图')
            return
        if self.preview_pending:
            return
        self.show_preview(None, '正在加载缩略图…')
        self.preview_pending = True
        query = self.last_query
        connection = query[2]
        account = self.account

        def load():
            with PixivClient(account, connection) as client:
                return client.thumbnail(artwork.preview)

        def loaded(image, error):
            self.preview_pending = False
            if self.last_query is query and self.active_preview() == artwork.identifier:
                self.show_preview(image, '缩略图加载失败' if error else '')
            elif self.preview_after is None:
                self.load_preview()

        self.submit(load, loaded)

    def open_work(self):
        identifier = self.active_preview()
        if identifier in self.results:
            webbrowser.open(f'https://www.pixiv.net/artworks/{identifier}')

    def add_checked(self):
        if not self.checked:
            self.queue_status.set('请先点击勾选栏选择要下载的作品。')
            return
        try:
            if not self.folder.get().strip():
                raise ValueError('请选择保存位置。')
            folder = Path(self.folder.get()).expanduser().resolve()
            connection = self.connection()
        except (ValueError, OSError) as exc:
            self.queue_status.set(str(exc))
            return
        added = 0
        already_added = {(task.artwork.identifier, task.folder) for task in self.tasks.values()}
        for identifier, artwork in self.results.items():
            if identifier not in self.checked or (identifier, folder) in already_added:
                continue
            key = self.download_table.insert('', 'end',
                                             values=(identifier, artwork.title, identifier, '全部', '—', '等待中'))
            self.tasks[key] = Task(artwork, folder, connection)
            added += 1
        self.queue_status.set(f'已添加 {added} 项。重复作品已跳过。')
        self.clear_checked()
        self.next_task()

    def waiting(self):
        key = next(iter(self.download_table.selection()), '')
        task = self.tasks.get(key)
        return (key, task) if task and task.state == 'waiting' else (None, None)

    def edit_queue_cell(self, event):
        column = self.download_table.identify_column(event.x)
        identifier = self.download_table.identify_row(event.y)
        if identifier and column in ('#3', '#4'):
            self.download_table.selection_set(identifier)
            return self.edit_name() if column == '#3' else self.edit_pages()

    def edit_name(self):
        return self.edit_task('name')

    def edit_pages(self):
        return self.edit_task('pages')

    def edit_task(self, field):
        key, task = self.waiting()
        if task is None or self.editing:
            self.queue_status.set('请选中一个等待中的任务。')
            return
        self.editing = True
        try:
            if field == 'name':
                value = simpledialog.askstring('保存名', '输入文件主名，留空使用作品 ID。',
                                               initialvalue=task.save_name, parent=self)
                if value is not None:
                    task.save_name = validate_save_name(value)
                    self.download_table.set(key, 'name', task.save_name or task.artwork.identifier)
            else:
                value = simpledialog.askstring('下载页码', f'共 {task.artwork.pages} 页，留空下载全部。',
                                               initialvalue=task.pages, parent=self)
                if value is not None:
                    selected_pages(value, task.artwork.pages)
                    task.pages = value.strip()
                    self.download_table.set(key, 'pages', task.pages or '全部')
        except ValueError as exc:
            self.queue_status.set(str(exc))
        finally:
            self.editing = False
            self.next_task()
        return 'break'

    def start(self):
        if self.authorizing:
            self.queue_status.set('请等待 Pixiv 授权完成。')
            return
        self.running = True
        self.next_task()

    def pause(self):
        self.running = False
        self.queue_status.set('后续任务已暂停。')

    def interrupt(self):
        if self.current is None or self.confirming:
            return
        current = self.current
        self.confirming = True
        try:
            if messagebox.askyesno('确认中断', '中断当前 Pixiv 任务并暂停后续队列？已完成的图片会保留。',
                                   default='no', parent=self):
                self.running = False
                if self.current == current:
                    self.cancel.set()
                    self.queue_status.set('正在中断，等待当前请求返回。')
        finally:
            self.confirming = False
            self.next_task()

    def remove(self):
        key = next(iter(self.download_table.selection()), '')
        if key in self.tasks and key != self.current:
            self.download_table.delete(key)
            del self.tasks[key]

    def open_folder(self):
        key = next(iter(self.download_table.selection()), '')
        task = self.tasks.get(key)
        try:
            if not task and not self.folder.get().strip():
                raise ValueError('请选择保存位置。')
            folder = task.folder if task else Path(self.folder.get()).expanduser()
            os.startfile(folder)
        except (OSError, ValueError):
            self.queue_status.set('保存目录尚未创建或无法打开。')

    def progress(self, key, done, total):
        self.download_table.set(key, 'progress', f'{done}/{total} 张')

    def next_task(self):
        if not self.running or self.current is not None or self.editing or self.authorizing or self.confirming:
            return
        key = next((key for key, task in self.tasks.items() if task.state == 'waiting'), None)
        if key is None:
            self.running = False
            return
        task, account = self.tasks[key], self.account
        self.current = key
        self.cancel = cancel = threading.Event()
        task.state = 'active'
        self.download_table.set(key, 'state', '下载中')
        self.queue_status.set(f'正在下载 {task.artwork.title}')

        def download():
            with PixivClient(account, task.connection) as client:
                return client.download(task.artwork, task.pages, task.folder, task.save_name, cancel,
                                       lambda done, total: self.events.put((self.progress, (key, done, total))))

        def completed(path, error):
            if isinstance(error, DownloadCancelled):
                task.state, label = 'cancelled', '已中断'
            elif error:
                reason = '保存目标已存在。' if isinstance(error, FileExistsError) else str(error)
                task.state, label = 'failed', f'失败 · {reason}'
            else:
                task.state, label = 'done', '完成'
            self.download_table.set(key, 'state', label)
            self.queue_status.set(f'{task.artwork.title} · {path or label}')
            self.current = None
            if isinstance(error, PixivAuthRequired):
                self.pause()
                self.queue_status.set(f'{label}。后续队列已暂停。')
            self.next_task()

        self.submit(download, completed)


def valid_date(value):
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True
