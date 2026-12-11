# xiaoluJMDownloader v1.4

Windows 10/11 x64 桌面下载器，提供 JM、BT、Pornhub 三个下载页签与统一设置页。

## 启动

从 [v1.4 发布页](https://github.com/xiaolu565/xiaoluJMDownloader/releases/tag/v1.4) 下载 `xiaoluJMDownloader-v1.4-Windows-x64.zip`。完整解压后双击 `xiaoluJMDownloader.exe`。保留同级的 `_internal` 和 `aria2` 文件夹。便携包已附所需的 Python 运行时和下载库。

## 保存名

请在开始下载前填写主名，程序会添加相应扩展名。

| 下载页 | 如何修改 | 保存结果示例 |
| --- | --- | --- |
| JM | 双击等待任务的「保存名」，也可选中任务后按 F2。留空使用漫画 ID。 | 输入 `漫画收藏`，得到 `漫画收藏/` 和已启用的 `漫画收藏.zip`。 |
| BT | 在「选择文件」窗口双击某一行的「保存名」，也可选中该行按 F2 或点「修改保存名…」。留空恢复原文件名。 | 将 `资料/原名.pdf` 的主名改为 `阅读手册`，得到 `BT-…/资料/阅读手册.pdf`。 |
| Pornhub | 双击等待任务的「保存名」，也可选中任务后按 F2。留空使用视频 ID。 | 输入 `视频收藏`，下载的 MP4 保存为 `视频收藏/视频收藏.mp4`。 |

支持中文和空格。发生同名冲突时会提示，可修改保存名或保存位置。BT 保留种子的原扩展名和子目录，文件开始下载后沿用已确认的路径。

## Pornhub 下载

1. 在「Pornhub 下载」输入视频链接，例如含 viewkey 参数的页面地址，或直接输入 viewkey。多个任务用空格或换行分隔。
2. 填写保存位置及代理地址。点击「查询资料」可使用 pornhub-api 查询单个视频的标题、ID 和时长。
3. 点击「添加到列表」，可为等待任务修改保存名，再点击「开始队列」。任务按顺序解析与下载，视频文件和独立目录使用同一个主名。
4. 「暂停后续任务」会等待当前任务完成。「中断当前任务」会弹出二次确认，确认后等待当前网络请求结束或超时再停止。部分文件保留。
5. 单项失败会标记失败，后续任务继续。相同输出目录存在时会报错，重新下载前可更换位置或移走旧目录。

pornhub-api 的资料接口与媒体下载分开工作。资料接口出错时，可直接加入下载队列尝试。媒体解析与下载使用 yt-dlp。默认选择可用的最佳单文件音视频格式，优先 MP4。本版未附 FFmpeg，要求外部合并或转封装的格式可能无法完成。受登录、地区限制或上游接口变化影响的链接可能失败。

## 设置

「设置」可保存所有下载页共用的默认目录，以及各自的代理和超时。

- JM 请求默认 20 秒。
- BT Tracker 请求默认 20 秒，启动等待默认 180 秒。
- Pornhub 请求默认 30 秒，支持 HTTP、HTTPS、SOCKS5 和 SOCKS5H 代理。
- 保存设置后自动填入各下载页，重启继续使用。新任务保存添加时的参数。
- 默认目录留空时，JM 使用 `%USERPROFILE%\Downloads\xiaoluJMDownloader`。BT 与 Pornhub 分别使用其中的 `BT` 和 `Pornhub` 子目录。

设置保存在 `%LOCALAPPDATA%\xiaoluJMDownloader\settings.json`。升级时自动补充新增字段，并保留已保存的目录、代理和超时。

## JM 下载

1. 输入漫画 ID。多个 ID 可用空格、逗号、分号或换行分隔。查看章节时输入一个 ID，点击「查看章节」。
2. 选择保存位置及 JPG 或 PNG。章节留空或填 `all` 会下载全部章节，也可填 `1,3-5`。输出的章节目录使用原章节序号。动图转换时保留首帧。
3. 按需启用「打包为 ZIP」。启用后可填写 AES ZIP 密码和选择打包后删除原图片。原图片仅在压缩包校验并保存成功后删除。解压加密包需使用支持 AES ZIP 的工具。
4. 点击「添加到列表」，按需修改保存名，再点「开始队列」。界面显示任务进度，可暂停后续任务、移除等待任务或打开保存位置。
5. 「中断当前任务」需二次确认，已下载文件会保留。累计三次请求超时会中断当前任务并暂停队列，其他单项失败后继续执行队列。

## BT 下载

1. 选择保存位置，打开 `.torrent` 或解析包含 BT v1 信息哈希的磁力链接。
2. 解析后打开「选择文件」，默认全选，可用 Ctrl 或 Shift 多选。可逐个修改保存名，再点「开始下载」。每个任务保存在独立的 `BT-*` 子目录。
3. 磁力等待元数据时，可点「补充种子…」。程序会校验本地种子与磁力任务的哈希，匹配后进入文件选择。
4. 任务列表显示进度、连接数、做种者数量与上传、下载速度。支持暂停、继续、打开任务目录和移除，移除时保留已下载文件。点击「诊断…」可查看节点汇总。
5. 默认在下载完成后停止做种。勾选「下载完成后做种」后，分享率达到 1 或经过 60 分钟会停止。

BT 页的 HTTP 代理适用于 HTTP(S) 请求。BT 节点、DHT 和 UDP Tracker 使用直连，DHT 引导为 `dht.transmissionbt.com:6881`。可为公开种子启用「补充公开 Tracker」。超过启动等待时间仍未收到元数据或文件数据时，任务会暂停，可点「继续」重试。

## 源码运行和构建

本版采用 Python 3.12，满足 pornhub-api 0.4.0 的 Python 版本限制。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src/gui.py
```

运行源码时将 `aria2c.exe` 放入`src/aria2/` 目录或加入 PATH。JM 命令行模式下载单个 ID 也可使用 `--save-name`。

```powershell
.\.venv\Scripts\python.exe src/downloader.py 123456 -o "D:\Downloads" --save-name "漫画收藏"
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python.exe -m PyInstaller xiaoluJMDownloader.spec
```

构建后将 aria2 程序及其随附许可文件放在 `dist/xiaoluJMDownloader/aria2/`。

## 开源项目

- [Derfirm/pornhub-api](https://github.com/Derfirm/pornhub-api)，MIT，提供资料查询。
- [yt-dlp](https://github.com/yt-dlp/yt-dlp)，提供视频解析和媒体下载。
- [JMComic-Crawler-Python](https://github.com/hect0x7/JMComic-Crawler-Python)，提供 JM API、下载与图片解码。
- aria2 提供 BT 引擎，应用通过本地 JSON-RPC 控制。单文件重命名使用 `index-out`。[aria2 1.37.0](https://github.com/aria2/aria2/releases/tag/release-1.37.0) · [index-out 文档](https://aria2.github.io/manual/en/html/aria2c.html#cmdoption-index-out)
- [CPython](https://github.com/python/cpython) 和 [Tcl/Tk](https://www.tcl-lang.org/)，提供运行时及界面。
- [Pillow](https://github.com/python-pillow/Pillow)，提供图片格式转换。
- [pyzipper](https://github.com/danifus/pyzipper)、[PyCryptodome](https://github.com/Legrandin/pycryptodome)，提供 ZIP 和加密处理。
- [requests](https://github.com/psf/requests)、[pydantic](https://github.com/pydantic/pydantic)，为 pornhub-api 提供请求与返回模型。
- [curl_cffi](https://github.com/lexiforest/curl_cffi)、[commonX](https://pypi.org/project/commonX/) 与 [PyYAML](https://github.com/yaml/pyyaml)，是 JM 下载相关依赖。
- [PyInstaller](https://github.com/pyinstaller/pyinstaller)，用于便携包构建。

完整运行依赖及版本见 `requirements.txt`，发行包附有第三方许可文件。 [aria2 对应版本源码](https://github.com/aria2/aria2/tree/release-1.37.0)
