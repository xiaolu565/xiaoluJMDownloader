# xiaoluJMDownloader v1.5

Windows 10/11 x64 桌面下载器，提供 JM、BT、Pornhub、Pixiv 下载页和统一设置页。

## v1.5 更新

- JM 更新至 `jmcomic 2.7.15`，新增按 ID 预览和全作品 ID 范围随机抽选。抽中作品后先看详情和封面，再确认加入队列。
- 新增 Pixiv 下载页，支持单作品链接、画师作品、公开与本人私密收藏、标签搜索和排行榜。结果可分页预览、勾选、选页和批量入队。
- Pixiv 支持浏览器登录兑换授权码，也可以导入已有刷新令牌。设置页新增 Pixiv 代理和请求超时。

## 启动

下载 `xiaoluJMDownloader-v1.5-Windows-x64.zip`，完整解压后双击 `xiaoluJMDownloader.exe`。保留同级的 `_internal` 和 `aria2` 文件夹。便携包已附 Python 运行时和下载库。[GitHub v1.5 发布页](https://github.com/xiaolu565/xiaoluJMDownloader/releases/tag/v1.5)

## 保存名

请在开始下载前填写主名，程序会添加相应扩展名。

| 下载页 | 如何修改 | 保存结果示例 |
| --- | --- | --- |
| JM | 双击等待任务的「保存名」，也可选中任务后按 F2。留空使用漫画 ID。 | 输入 `漫画收藏`，得到 `漫画收藏/` 和已启用的 `漫画收藏.zip`。 |
| BT | 在「选择文件」窗口双击某一行的「保存名」，也可选中该行按 F2 或点「修改保存名…」。留空恢复原文件名。 | 将 `资料/原名.pdf` 的主名改为 `阅读手册`，得到 `BT-…/资料/阅读手册.pdf`。 |
| Pornhub | 双击等待任务的「保存名」，也可选中任务后按 F2。留空使用视频 ID。 | 输入 `视频收藏`，下载的 MP4 保存为 `视频收藏/视频收藏.mp4`。 |
| Pixiv | 双击等待任务的「保存名」，也可按 F2 或点「修改保存名…」。留空使用作品 ID。 | 单图保存为 `插画.png`。多页作品保存在 `插画/001.png`、`插画/003.jpg` 等文件中。 |

支持中文和空格。发生同名冲突时会提示，可修改保存名或保存位置。BT 保留种子的原扩展名和子目录，文件开始下载后沿用已确认的路径。

## Pixiv 下载

打开「Pixiv 下载」，点「网页登录…」获取授权。

1. 打开的 Pixiv 网页中按 F12，切到「网络 / Network」，勾选「保留日志 / Preserve log」后再登录。
2. 登录完成后在网络面板筛选 `callback`，右键该请求复制网址。也可复制回调链接中的 `code` 参数值。
3. 尽快回到下载器粘贴网址或授权码，点「兑换授权」。兑换使用 Pixiv 页的代理和超时，网页登录使用浏览器自己的网络设置。
4. 授权成功后可直接查询和下载。若需要带到下次使用，可点「复制刷新令牌…」，确认后复制到剪贴板，妥善保管。已有 `refresh_token` 时可直接点「导入授权…」。

授权只在本次运行中保留。关闭程序后可重新网页登录，或重新导入之前保管的令牌。[Pixiv OAuth 流程参考](https://gist.github.com/ZipFile/c9ebedb224406f4f11845ab700124362)

| 入口 | 操作 |
| --- | --- |
| 作品链接 | 粘贴 `www.pixiv.net/artworks/作品ID` 或数字 ID，点击「加载作品」。支持一次粘贴多个。解析出一件作品时会自动勾选。 |
| 画师作品 | 粘贴 `www.pixiv.net/users/用户ID` 主页或输入用户 ID，选择「插画」或「漫画」，再点击「加载作品」。 |
| 收藏 | 留空查看自己的收藏，也可以粘贴用户主页或收藏链接查看对方的公开收藏。「我的私密收藏」读取当前授权账号的私密收藏。 |
| 标签搜索 | 输入标签，选择完全一致或部分一致，再加载作品。 |
| 排行榜 | 选择日榜、周榜、月榜或漫画日榜。日期可留空，也可输入 `YYYY-MM-DD`。 |

选中一行可在右侧预览缩略图。点击左侧勾选栏选择作品，也可点「勾选已载入」。有更多结果时点击「加载更多」，已勾选的作品会保留。点击「加入队列」后，可为等待任务填写保存名和页码。页码留空时下载全部，例如填 `1,3-5` 可选指定页。下载保留原图格式与页码。点击「开始队列」按顺序下载，进度按已完成的图片张数显示。「中断当前」会要求确认，已完成的图片会保留。

当前支持插画、漫画原图下载。动图作品可预览缩略图。查询和下载使用当前账号可访问的内容。

## Pornhub 下载

1. 在「Pornhub 下载」输入视频链接，例如含 viewkey 参数的页面地址，或直接输入 viewkey。多个任务用空格或换行分隔。
2. 填写保存位置及代理地址。点击「查询资料」可使用 pornhub-api 查询单个视频的标题、ID 和时长。
3. 点击「添加到列表」，可为等待任务修改保存名，再点击「开始队列」。任务按顺序解析与下载，视频文件和独立目录使用同一个主名。
4. 「暂停后续任务」会等待当前任务完成。「中断当前任务」会弹出二次确认，确认后等待当前网络请求结束或超时再停止。部分文件保留。
5. 单项失败会标记失败，后续任务继续。相同输出目录存在时会报错，重新下载前可更换位置或移走旧目录。

pornhub-api 的资料接口与媒体下载分开工作。资料接口出错时，可直接加入下载队列尝试。媒体解析与下载使用 yt-dlp。默认选择可用的最佳单文件音视频格式，优先 MP4。本版未附 FFmpeg，要求外部合并或转封装的格式可能无法完成。受登录、地区限制或上游接口变化影响的链接可能失败。

## 设置

「设置」可保存所有下载页共用的默认目录，以及各自的代理和超时。

| 下载页 | 默认超时 | 支持的代理 |
| --- | --- | --- |
| JM | 单次请求 20 秒 | HTTP、HTTPS、SOCKS5、SOCKS5H |
| BT | Tracker 请求 20 秒，启动等待 180 秒 | HTTP |
| Pornhub | 单次请求 30 秒 | HTTP、HTTPS、SOCKS5、SOCKS5H |
| Pixiv | 单次请求 30 秒 | HTTP、HTTPS、SOCKS5、SOCKS5H |

默认目录留空时，JM 使用 `%USERPROFILE%\Downloads\xiaoluJMDownloader`，另外三个下载页分别使用其中的 `BT`、`Pornhub` 和 `Pixiv` 子目录。各下载页可临时填写自己的保存位置与代理。任务使用入队时的设置。

设置保存在 `%LOCALAPPDATA%\xiaoluJMDownloader\settings.json`，升级时会保留已保存的值并补充新增字段。若旧版已保存较短的 BT 超时，可在设置页调整。Pixiv 授权令牌仅保存在运行内存中。

## JM 下载

JM 使用 `jmcomic 2.7.15`。输入一个漫画 ID 后点击「预览漫画…」或按回车，可查看缩略图、标题、作者、标签、章数、页数和简介。队列中双击漫画 ID 也能打开预览。

「随机抽选…」在 1 到 JM 最新作品 ID 的范围中随机抽取。程序会跳过空号、章节 ID 和最近抽到的作品，显示可查询作品的详情和缩略图。单轮查不到作品时可点「再抽一次」。点「确认下载（加入队列）」会使用 JM 页当前的保存位置、图片格式、章节和 ZIP 设置。队列暂停时，回到 JM 页点「开始队列」即可下载。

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

BT 页的 HTTP 代理适用于 HTTP(S) 请求。BT 节点、DHT 和 UDP Tracker 使用直连，DHT 引导为 `dht.transmissionbt.com:6881`。可为公开种子启用「补充公开 Tracker」。超过启动等待时间仍未收到元数据或文件数据时，任务会暂停，可点「继续」重试。排队和选文件时间不计入启动等待。任务列表保存在当前运行期间，退出后已落盘的文件仍保留。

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
- [PixivPy3](https://github.com/upbit/pixivpy)，Unlicense，提供 Pixiv 授权、作品详情、画师作品、收藏、标签搜索和排行榜接口。
- Pixiv 网页授权参考 [Pixiv OAuth Flow](https://gist.github.com/ZipFile/c9ebedb224406f4f11845ab700124362) 和 [get-pixivpy-token](https://github.com/eggplants/get-pixivpy-token)。
- [cloudscraper](https://github.com/VeNoMouS/cloudscraper)、[requests-toolbelt](https://github.com/requests/toolbelt) 和 [pyparsing](https://github.com/pyparsing/pyparsing)，是 PixivPy3 的网络与解析依赖。
- [JMComic-Crawler-Python](https://github.com/hect0x7/JMComic-Crawler-Python)，提供 JM 的详情、排行榜、封面、下载与图片解码。[jmcomic 2.7.15](https://pypi.org/project/jmcomic/2.7.15/)
- aria2 提供 BT 引擎，应用通过本地 JSON-RPC 控制。单文件重命名使用 `index-out`。[aria2 1.37.0](https://github.com/aria2/aria2/releases/tag/release-1.37.0) · [index-out 文档](https://aria2.github.io/manual/en/html/aria2c.html#cmdoption-index-out)
- [CPython](https://github.com/python/cpython) 和 [Tcl/Tk](https://www.tcl-lang.org/)，提供运行时及界面。
- [Pillow](https://github.com/python-pillow/Pillow)，提供图片格式转换。
- [pyzipper](https://github.com/danifus/pyzipper)、[PyCryptodome / PyCryptodomeX](https://github.com/Legrandin/pycryptodome)，提供 ZIP 和加密处理。
- [requests](https://github.com/psf/requests)、[pydantic](https://github.com/pydantic/pydantic)，为 pornhub-api 提供请求与返回模型。
- [curl_cffi](https://github.com/lexiforest/curl_cffi)、[commonX](https://pypi.org/project/commonX/) 与 [PyYAML](https://github.com/yaml/pyyaml)，是 JM 下载相关依赖。
- [CFFI](https://github.com/python-cffi/cffi)、[pycparser](https://github.com/eliben/pycparser)、[certifi](https://github.com/certifi/python-certifi)、[PySocks](https://github.com/Anorov/PySocks)、[urllib3](https://github.com/urllib3/urllib3)、[idna](https://github.com/kjd/idna)、[charset-normalizer](https://github.com/jawah/charset_normalizer) 与 [typing-extensions](https://github.com/python/typing_extensions)，提供网络、证书、代理和类型支持。
- [PyInstaller](https://github.com/pyinstaller/pyinstaller)，用于便携包构建。

完整运行依赖及版本见 `requirements.txt`，发行包附有第三方许可文件。 [aria2 对应版本源码](https://github.com/aria2/aria2/tree/release-1.37.0)
