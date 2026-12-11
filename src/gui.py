import os
import queue
import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox
from PIL import ImageTk
from downloader import download, list_chapters, preview_album, select_chapters
from jmcomic import DownloadControl
from bt_downloader import BTPage
from ph_downloader import PornhubPage
from pixiv_page import PixivPage
from preferences import DEFAULTS, load_settings, normalize_proxy, save_settings, validate_save_name

class App:
    def __init__(self, root):
        self.root=root
        root.title('xiaoluJMDownloader v1.5')
        root.geometry('1000x760')
        root.minsize(950,650)
        self.events=queue.Queue()
        self.tasks={}
        self.running=False
        self.active=False
        self.current=None
        self.counter=0
        self.name_editor = None
        self.preview_window = None
        self.preview_job = None
        self.recent_draws = []
        self.ids=tk.StringVar()
        self.defaults = load_settings()
        self.default_download_dir = Path.home() / 'Downloads' / 'xiaoluJMDownloader'
        self.folder = tk.StringVar()
        self.proxy = tk.StringVar(value=self.defaults['jm_proxy'])
        self.password=tk.StringVar()
        self.pack_zip = tk.BooleanVar(value=True)
        self.delete_original = tk.BooleanVar(value=False)
        self.fmt=tk.StringVar(value='jpg')
        self.chapters=tk.StringVar(value='all')
        tabs = ttk.Notebook(root)
        tabs.pack(fill='both', expand=True)
        f = ttk.Frame(tabs, padding=20)
        tabs.add(f, text='JM 下载')
        self.bt = BTPage(tabs)
        self.ph = PornhubPage(tabs)
        self.pixiv = PixivPage(tabs)
        self.apply_network_defaults()
        self.apply_download_directory()
        tabs.add(self.bt, text='BT 下载')
        tabs.add(self.ph, text='Pornhub 下载')
        tabs.add(self.pixiv, text='Pixiv 下载')
        self.build_settings_tab(tabs)
        f.columnconfigure(1,weight=1)
        ttk.Label(f,text='xiaoluJMDownloader',font=('Microsoft YaHei UI',22,'bold')).grid(row=0,column=0,columnspan=3,sticky='w',pady=10)
        for row,label,var in [(1,'漫画 ID',self.ids),(2,'保存位置',self.folder),(3,'代理地址',self.proxy),(5,'章节序号',self.chapters)]:
            ttk.Label(f,text=label).grid(row=row,column=0,padx=(0,15),pady=7,sticky='w')
            entry = ttk.Entry(f,textvariable=var)
            entry.grid(row=row,column=1,sticky='ew')
            if row == 1:
                entry.bind('<Return>', lambda _: self.preview_jm())
        discovery = ttk.Frame(f)
        discovery.grid(row=1, column=2, sticky='w', padx=8)
        ttk.Button(discovery, text='预览漫画…', command=self.preview_jm).pack(side='left')
        ttk.Button(discovery, text='随机抽选…', command=self.draw_jm).pack(side='left', padx=(5, 0))
        ttk.Checkbutton(f, text='打包为 ZIP', variable=self.pack_zip).grid(row=4,column=0,sticky='w',pady=7)
        self.zip_options = ttk.Frame(f)
        self.zip_options.grid(row=4,column=1,columnspan=2,sticky='w')
        ttk.Label(self.zip_options,text='ZIP 密码（可留空）').pack(side='left',padx=(0,8))
        ttk.Entry(self.zip_options,textvariable=self.password,show='*',width=24).pack(side='left')
        ttk.Checkbutton(self.zip_options,text='打包后删除原图片',variable=self.delete_original).pack(side='left',padx=16)
        self.pack_zip.trace_add('write', self.toggle_zip_options)
        ttk.Button(f,text='浏览…',command=self.browse).grid(row=2,column=2,padx=8)
        ttk.Button(f,text='查看章节',command=self.chapters_list).grid(row=5,column=2,padx=8)
        opts=ttk.Frame(f)
        opts.grid(row=6,column=0,columnspan=3,sticky='w',pady=8)
        ttk.Label(opts,text='图片格式：').pack(side='left')
        ttk.Combobox(opts,textvariable=self.fmt,values=['jpg','png'],state='readonly',width=8).pack(side='left')
        ttk.Label(opts,text='  章节默认 all，也可填 1,3-5；代理可留空').pack(side='left')
        ttk.Label(f,text='多个 ID 用空格或逗号分隔。双击等待任务的「保存名」编辑，留空使用 ID。').grid(row=7,column=0,columnspan=3,sticky='w')
        buttons=ttk.Frame(f)
        buttons.grid(row=8,column=0,columnspan=3,sticky='w',pady=12)
        for text,command in [('添加到列表',self.add),('开始队列',self.start),('暂停后续任务',self.pause),('中断当前任务',self.interrupt),('移除等待任务',self.remove),('打开保存位置',self.open_folder)]:
            ttk.Button(buttons,text=text,command=command).pack(side='left',padx=3)
        self.table=ttk.Treeview(f,columns=('id','name','format','chapters','package','status'),show='headings',height=9)
        for key,title,width in [('id','漫画 ID',95),('name','保存名',230),('format','格式',55),('chapters','章节',110),('package','保存方式',150),('status','状态',215)]:
            self.table.heading(key,text=title)
            self.table.column(key,width=width)
        self.table.grid(row=9,column=0,columnspan=3,sticky='nsew')
        self.table.bind('<Double-1>', self.edit_save_name)
        self.table.bind('<F2>', self.edit_save_name)
        self.table.bind('<Double-1>', self.preview_queue_id, add='+')
        f.rowconfigure(9,weight=1)
        self.status=tk.StringVar(value='等待添加任务')
        ttk.Label(f,textvariable=self.status).grid(row=10,column=0,columnspan=3,sticky='w',pady=10)
        self.bar=ttk.Progressbar(f,maximum=100)
        self.bar.grid(row=11,column=0,columnspan=3,sticky='ew')
        self.log=tk.Text(f,height=7,wrap='word',state='disabled')
        self.log.grid(row=12,column=0,columnspan=3,sticky='ew',pady=10)
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.after(100,self.poll)

    def apply_network_defaults(self):
        self.bt.proxy.set(self.defaults['bt_proxy'])
        self.bt.tracker_timeout = self.defaults['bt_tracker_timeout']
        self.bt.start_timeout = self.defaults['bt_start_timeout']
        self.ph.proxy.set(self.defaults['ph_proxy'])
        self.ph.timeout = self.defaults['ph_timeout']
        self.pixiv.proxy.set(self.defaults['pixiv_proxy'])
        self.pixiv.timeout = self.defaults['pixiv_timeout']

    def apply_download_directory(self):
        directory = self.defaults['download_dir']
        self.folder.set(directory or str(self.default_download_dir))
        self.bt.folder.set(directory or str(self.default_download_dir / 'BT'))
        self.ph.folder.set(directory or str(self.default_download_dir / 'Pornhub'))
        self.pixiv.folder.set(directory or str(self.default_download_dir / 'Pixiv'))

    def build_settings_tab(self, tabs):
        page = ttk.Frame(tabs, padding=24)
        tabs.add(page, text='设置')
        page.columnconfigure(1, weight=1)
        self.settings_fields = {}
        fields = [
            ('download_dir', '默认下载目录'),
            ('jm_proxy', 'JM 默认代理'),
            ('bt_proxy', 'BT 默认 HTTP 代理'),
            ('ph_proxy', 'Pornhub 默认代理'),
            ('pixiv_proxy', 'Pixiv 默认代理'),
            ('jm_timeout', 'JM 单次请求超时（秒）'),
            ('bt_tracker_timeout', 'BT Tracker 请求超时（秒）'),
            ('bt_start_timeout', 'BT 启动等待（秒）'),
            ('ph_timeout', 'Pornhub 单次请求超时（秒）'),
            ('pixiv_timeout', 'Pixiv 单次请求超时（秒）'),
        ]
        for row, (key, label) in enumerate(fields):
            value = tk.StringVar(value=self.defaults[key])
            self.settings_fields[key] = value
            ttk.Label(page, text=label).grid(row=row, column=0, sticky='w', padx=(0, 16), pady=8)
            ttk.Entry(page, textvariable=value).grid(row=row, column=1, sticky='ew')
            if key == 'download_dir':
                ttk.Button(page, text='浏览…', command=self.browse_default_directory).grid(
                    row=row, column=2, padx=(8, 0))
        ttk.Label(page, wraplength=750, text=(
            '代理留空使用直连。BT 的 HTTP 代理只用于 HTTP(S) 请求，节点与 DHT 仍直连。\n'
            'BT 启动等待分别计算元数据等待和开始下载后的首批数据等待，不含排队与选文件时间。\n'
            '默认下载目录用于所有下载页，留空则使用程序原来的下载位置。\n'
            '保存后会填入下载页的目录和代理，新设置用于之后添加的任务。'
        )).grid(row=len(fields), column=0, columnspan=3, sticky='w', pady=16)
        buttons = ttk.Frame(page)
        buttons.grid(row=len(fields) + 1, column=0, columnspan=3, sticky='w')
        ttk.Button(buttons, text='保存设置', command=self.save_preferences).pack(side='left')
        ttk.Button(buttons, text='恢复默认值', command=self.reset_preferences).pack(side='left', padx=10)
        self.preferences_status = tk.StringVar()
        ttk.Label(page, textvariable=self.preferences_status).grid(
            row=len(fields) + 2, column=0, columnspan=3, sticky='w', pady=12)

    def browse_default_directory(self):
        directory = filedialog.askdirectory(parent=self.root)
        if directory:
            self.settings_fields['download_dir'].set(directory)

    def reset_preferences(self):
        for key, value in DEFAULTS.items():
            self.settings_fields[key].set(value)
        self.preferences_status.set('已填入默认值，点击「保存设置」应用。')

    def save_preferences(self):
        try:
            saved = save_settings({key: field.get() for key, field in self.settings_fields.items()})
        except (ValueError, OSError) as exc:
            messagebox.showerror('无法保存设置', str(exc), parent=self.root)
            return
        self.defaults = saved
        for key, value in saved.items():
            self.settings_fields[key].set(value)
        self.proxy.set(saved['jm_proxy'])
        self.apply_network_defaults()
        self.apply_download_directory()
        self.preferences_status.set('设置已保存。')

    def toggle_zip_options(self, *_):
        if self.pack_zip.get():
            self.zip_options.grid()
        else:
            self.zip_options.grid_remove()

    def edit_save_name(self, event):
        if self.name_editor is not None:
            return
        if event.keysym == 'F2':
            key = self.table.focus()
        else:
            if self.table.identify_column(event.x) != '#2':
                return
            key = self.table.identify_row(event.y)
        task = self.tasks.get(key)
        if not task or task['state'] != 'waiting':
            return
        self.table.see(key)
        bounds = self.table.bbox(key, 'name')
        if not bounds:
            return
        editor = ttk.Entry(self.table)
        editor.insert(0, task['settings'].get('save_name', ''))
        x,y,width,height = bounds
        editor.place(x=x,y=y,width=width,height=height)
        self.name_editor = (key, editor)
        editor.bind('<Return>', lambda _: self.finish_save_name())
        editor.bind('<Escape>', lambda _: self.finish_save_name(cancel=True))
        editor.bind('<FocusOut>', lambda _: self.finish_save_name())
        editor.focus_set()
        editor.select_range(0, 'end')
        return 'break'

    def finish_save_name(self, cancel=False):
        if self.name_editor is None:
            return True
        key, editor = self.name_editor
        self.name_editor = None
        task = self.tasks.get(key)
        if not cancel and task and task['state'] == 'waiting':
            try:
                name = validate_save_name(editor.get())
            except ValueError as exc:
                self.running = False
                self.name_editor = (key, editor)
                # Avoid re-entering the validation callback while the modal steals focus.
                editor.unbind('<FocusOut>')
                messagebox.showerror('保存名无效', str(exc), parent=self.root)
                editor.focus_set()
                editor.bind('<FocusOut>', lambda _: self.finish_save_name())
                return False
            task['settings']['save_name'] = name
            self.table.set(key, 'name', name or f"{task['id']}（默认）")
        editor.destroy()
        if self.running:
            self.root.after_idle(self.next_task)
        return True

    def browse(self):
        path=filedialog.askdirectory()
        if path:self.folder.set(path)
    def open_folder(self):
        try:
            path=Path(self.folder.get()).expanduser().resolve()
            path.mkdir(parents=True,exist_ok=True)
            os.startfile(path)
        except Exception as exc:messagebox.showerror('打开失败',str(exc))
    def parse_ids(self):
        tokens=re.split(r'[\s,，;；]+',self.ids.get().strip())
        if any(not re.fullmatch(r'(?:JM)?[0-9]+',t,re.I) for t in tokens):raise ValueError('请输入数字 ID')
        return list(dict.fromkeys(str(int(re.sub('^JM','',t,flags=re.I))) for t in tokens))
    def settings(self):
        if not self.folder.get().strip():raise ValueError('请选择保存位置')
        proxy = normalize_proxy(self.proxy.get(), ('http', 'https', 'socks5', 'socks5h'))
        pack = self.pack_zip.get()
        return dict(destination=str(Path(self.folder.get()).expanduser().resolve()),proxy=proxy,
                    request_timeout=self.defaults['jm_timeout'],
                    password=self.password.get() if pack else '', pack_zip=pack,
                    delete_original=pack and self.delete_original.get(),
                    image_format=self.fmt.get(),chapters=self.chapters.get().strip() or 'all')
    def add(self):
        try:ids,settings=self.parse_ids(),self.settings()
        except ValueError as exc:messagebox.showerror('输入错误',str(exc));return
        self.add_jm_tasks(ids, settings)
        self.ids.set('')

    def add_jm_tasks(self, ids, settings):
        added = 0
        for aid in ids:
            if any(t['id']==aid and t['settings']['destination']==settings['destination'] for t in self.tasks.values()):continue
            self.counter+=1
            key=str(self.counter)
            self.tasks[key]=dict(id=aid,settings=settings.copy(),state='waiting')
            mode = '仅图片'
            if settings['pack_zip']:
                mode = '仅 ZIP' if settings['delete_original'] else 'ZIP + 图片'
            self.table.insert('','end',iid=key,values=(aid,f'{aid}（默认）',settings['image_format'],settings['chapters'],mode,'等待中'))
            added += 1
        if self.running:self.next_task()
        return added

    def preview_jm(self):
        try:
            ids = self.parse_ids()
            if len(ids) != 1:
                raise ValueError('预览时请只输入一个漫画 ID。')
        except ValueError as exc:
            messagebox.showerror('无法预览', str(exc), parent=self.root)
            return
        self.open_jm_preview(ids[0])

    def preview_queue_id(self, event):
        if self.table.identify_column(event.x) == '#1':
            task = self.tasks.get(self.table.identify_row(event.y))
            if task:
                self.open_jm_preview(task['id'])
                return 'break'

    def draw_jm(self):
        self.open_jm_preview(None)

    def open_jm_preview(self, identifier):
        if self.preview_window is not None:
            self.preview_window.lift()
            return
        if self.preview_job is not None:
            self.write('上一次预览请求仍在结束，请稍后重试。')
            return
        window = tk.Toplevel(self.root)
        self.preview_window = window
        window.title('JM 随机抽选' if identifier is None else f'JM 作品预览 · {identifier}')
        window.transient(self.root)
        window.bind('<Escape>', lambda _: window.destroy())
        window.geometry('700x450')
        window.minsize(585, 365)
        layout = ttk.Frame(window, padding=15)
        layout.pack(fill='both', expand=True)
        layout.columnconfigure(1, weight=1)
        layout.rowconfigure(1, weight=1)
        cover = ttk.Label(layout, text='正在加载封面…', width=24, anchor='center')
        cover.grid(row=0, column=0, rowspan=2, sticky='nsew', padx=(0, 15))
        heading = ttk.Label(layout, font=('Microsoft YaHei UI', 12, 'bold'), wraplength=400)
        heading.grid(row=0, column=1, sticky='ew')
        details = tk.Text(layout, height=8, width=36, wrap='word', state='disabled', relief='flat')
        details.grid(row=1, column=1, sticky='nsew', pady=(7, 0))
        status = tk.StringVar(master=window)
        ttk.Label(layout, textvariable=status, wraplength=560).grid(
            row=2, column=0, columnspan=2, sticky='w', pady=(9, 3))
        actions = ttk.Frame(layout)
        actions.grid(row=3, column=0, columnspan=2, sticky='ew')
        current = None

        def confirm():
            if current is None:
                return
            try:
                settings = self.settings()
                select_chapters(settings['chapters'], current.chapters)
            except (ValueError, OSError) as exc:
                status.set(str(exc))
                return
            added = self.add_jm_tasks([current.identifier], settings)
            status.set('已加入下载队列。' if added else '该作品已在此保存目录的队列中。')
            if added and not self.running:
                status.set('已加入下载队列。在 JM 下载页点击「开始队列」即可下载。')
            confirm_button.state(['disabled'])

        confirm_button = ttk.Button(actions, text='确认下载（加入队列）', command=confirm, state='disabled')
        confirm_button.pack(side='right')
        ttk.Button(actions, text='关闭', command=window.destroy).pack(side='right', padx=7)
        again = ttk.Button(actions, text='再抽一次' if identifier is None else '重新加载')
        again.pack(side='left')

        def set_details(text):
            details.configure(state='normal')
            details.delete('1.0', 'end')
            details.insert('1.0', text)
            details.configure(state='disabled')

        def load():
            nonlocal current
            try:
                proxy = normalize_proxy(self.proxy.get(), ('http', 'https', 'socks5', 'socks5h'))
            except ValueError as exc:
                status.set(str(exc))
                return
            timeout = self.defaults['jm_timeout']
            excluded = tuple(self.recent_draws)
            current = None
            heading.configure(text='正在抽选…' if identifier is None else '正在查询…')
            cover.configure(image='', text='正在加载封面…', width=24)
            cover.image = None
            set_details('')
            status.set('正在从 JM 全部作品的 ID 范围中抽选…' if identifier is None else '')
            confirm_button.state(['disabled'])
            again.state(['disabled'])

            def finished(result, error):
                nonlocal current
                self.preview_job = None
                if self.preview_window is not window:
                    return
                again.state(['!disabled'])
                if error:
                    heading.configure(text='暂时无法加载作品')
                    cover.configure(text='封面不可用')
                    status.set(error)
                    return
                current = result
                if identifier is None:
                    self.recent_draws = [*self.recent_draws[-19:], result.identifier]
                heading.configure(text=result.title)
                metadata = [f'作品 ID  {result.identifier}',
                            f'作者  {"、".join(result.authors) or "未知"}',
                            f'章节与页数  {result.chapters} 章 / {result.pages} 页',
                            f'标签  {"、".join(result.tags) or "无"}']
                if result.description:
                    metadata.extend(('', result.description))
                set_details('\n'.join(metadata))
                if result.cover is not None:
                    cover.image = ImageTk.PhotoImage(result.cover, master=window)
                    cover.configure(image=cover.image, text='', width=0)
                else:
                    cover.configure(text='封面不可用')
                confirm_button.state(['!disabled'])
                status.set('确认后使用 JM 下载页当前的保存和章节设置。')

            def work():
                try:
                    result = preview_album(identifier, proxy, request_timeout=timeout, excluded=excluded)
                    self.events.put(('jm_preview', finished, (result, None)))
                except Exception as exc:
                    error = str(exc) if isinstance(exc, ValueError) else 'JM 请求失败，请检查漫画 ID、代理或网络后重试。'
                    self.events.put(('jm_preview', finished, (None, error)))

            self.preview_job = threading.Thread(target=work, daemon=True)
            self.preview_job.start()

        def closed(event):
            if event.widget is window:
                self.preview_window = None

        window.bind('<Destroy>', closed)
        again.configure(command=load)
        load()

    def start(self):
        if not self.finish_save_name():
            return
        self.running=True
        self.next_task()
    def pause(self):
        self.running=False
        self.write('已暂停后续任务，当前任务继续。')
    def interrupt(self):
        if not self.active:
            messagebox.showinfo('中断任务', '当前没有运行中的下载任务。')
            return
        timeout = self.tasks[self.current]['settings']['request_timeout']
        if messagebox.askyesno('确认中断当前任务？', f'确定中断当前任务并暂停队列吗？\n已下载图片会保留，当前请求最多等待 {timeout} 秒结束。', default='no', icon='warning'):
            self.running = False
            self.control.cancel('用户手动中断任务')
            self.status.set('正在中断，请等待正在执行的操作结束…')

    def remove(self):
        if not self.finish_save_name():
            return
        for key in self.table.selection():
            if key!=self.current:
                del self.tasks[key]
                self.table.delete(key)
    def next_task(self):
        if self.active or not self.running or self.name_editor is not None:return
        key=next((k for k,t in self.tasks.items() if t['state']=='waiting'),None)
        if key is None:self.status.set('队列已完成');return
        self.active=True
        self.control=DownloadControl()
        self.current=key
        task=self.tasks[key]
        task['state']='running'
        self.bar.configure(value=0)
        self.table.set(key,'status','查询详情')
        self.status.set(task['id']+'：查询详情')
        def work():
            try:
                download(task['id'],**task['settings'],control=self.control,notify=lambda text:self.events.put(('log',key,text)),progress=lambda *p:self.events.put(('progress',key,p)))
                self.events.put(('done',key,'完成'))
            except Exception as exc:
                if self.control.is_cancelled:
                    self.events.put(('interrupted',key,self.control.reason))
                    return
                text=str(exc) if isinstance(exc,(ValueError,FileExistsError)) else type(exc).__name__+'：请检查 ID、网络、代理和磁盘'
                if self.control.is_cancelled:
                    self.events.put(('interrupted',key,self.control.reason))
                else:
                    self.events.put(('failed',key,text))
        threading.Thread(target=work,daemon=True).start()
    def chapters_list(self):
        try:
            ids=self.parse_ids()
            if len(ids)!=1:raise ValueError('请只输入一个漫画 ID')
            settings = self.settings()
            proxy = settings['proxy']
            request_timeout = settings['request_timeout']
        except ValueError as exc:messagebox.showerror('输入错误',str(exc));return
        def work():
            try:self.events.put(('chapters',None,list_chapters(ids[0],proxy,notify=lambda _:None,request_timeout=request_timeout)))
            except Exception as exc:self.events.put(('log',None,'查询失败：'+type(exc).__name__))
        threading.Thread(target=work,daemon=True).start()
    def write(self,text):
        self.log.configure(state='normal')
        self.log.insert('end',text+'\n')
        self.log.see('end')
        self.log.configure(state='disabled')
    def poll(self):
        while True:
            try:kind,key,data=self.events.get_nowait()
            except queue.Empty:break
            if kind=='log':self.write(data)
            elif kind=='jm_preview':
                key(*data)
            elif kind=='progress':
                stage,done,total=data
                self.bar.configure(value=100*done/total if total else 0)
                self.table.set(key,'status',f'{stage} {done}/{total}')
                self.status.set(f"{self.tasks[key]['id']}：{stage} {done}/{total}")
            elif kind in ('done','failed','interrupted'):
                self.tasks[key]['state']=kind
                self.table.set(key,'status',{'done':'完成','failed':'失败','interrupted':'已中断'}[kind])
                if kind=='interrupted': self.running=False
                self.write(f"{self.tasks[key]['id']}：{data}")
                self.status.set(self.tasks[key]['id']+'：'+{'done':'完成','failed':'失败','interrupted':'已中断'}[kind])
                if kind=='done':self.bar.configure(value=100)
                self.active=False
                self.current=None
                self.next_task()
            elif kind=='chapters':
                window=tk.Toplevel(self.root)
                window.title('章节列表')
                text=tk.Text(window,width=70,height=22)
                text.pack(fill='both',expand=True)
                text.insert('end','\n'.join(f'{i}. {title} [ID {pid}]' for i,pid,title in data))
                text.configure(state='disabled')
        self.root.after(100,self.poll)
    def close(self):
        if self.active:messagebox.showinfo('任务进行中','请先暂停队列并等待当前任务结束。')
        elif self.ph.current is not None:
            messagebox.showinfo('任务进行中', '请中断 Pornhub 当前任务并等待停止后退出。')
        elif self.pixiv.current is not None:
            messagebox.showinfo('任务进行中', '请中断 Pixiv 当前任务并等待停止后退出。')
        elif self.bt.confirm_close():
            self.bt.close(self.root.destroy)

if __name__=='__main__':
    root=tk.Tk()
    App(root)
    root.mainloop()
