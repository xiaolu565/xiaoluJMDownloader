# xiaoluJMDownloader

xiaoluJMDownloader 是 Windows 64 位桌面下载器。JM 下载支持按 ID 批量排队、选章和可选加密 ZIP。BT 下载支持种子和磁力链接、文件选择和节点诊断。两个页签分别设置代理，可以共用一个默认保存目录。

## 安装与启动

1. 到仓库的 [Releases](../../releases) 下载 `xiaoluJMDownloader-v1.3-Windows-x64.zip`。
2. 完整解压，保留与程序同级的 `_internal` 和 `aria2` 文件夹。
3. 双击 `xiaoluJMDownloader.exe`。便携包自带运行依赖。

## JM 下载

1. 打开「JM 下载」，输入数字 ID 或带 `JM` 前缀的 ID。多个 ID 可用空格、逗号、分号或换行分隔。
2. 选择保存位置和 JPG 或 PNG。填写代理可覆盖默认代理。JM 支持 HTTP、HTTPS、SOCKS5 和 SOCKS5H。查看章节时输入单个 ID，点击「查看章节」。章节留空或填写 `all` 下载全部，也可填 `1,3-5`。
3. 按需要勾选「打包为 ZIP」。勾选时可填写 AES ZIP 密码，或设置打包完成后删除原图片。程序先校验压缩包并保存成功，再尝试删除该任务的图片目录。未勾选打包时直接保存图片。
4. 点击「添加到列表」。双击等待任务的「保存名」单元格，或选中任务后按 F2 修改名称。留空使用 ID，例如 `123456` 和 `123456.zip`。各章按章节序号保存。同名输出会提示冲突。
5. 点击「开始队列」。程序按顺序执行任务并显示进度。可暂停后续任务、移除队列项或打开保存位置。「中断当前任务」需二次确认，已下载图片会保留。单项普通失败后队列会继续，累计三次请求超时会中断当前任务并暂停队列。

加密 ZIP 需要支持 AES ZIP 的解压工具。动图转换为 JPG 或 PNG 时取第一帧。章节选择使用「查看章节」显示的序号。

## BT 下载

1. 打开「BT 下载」，选择保存位置。点击「打开 .torrent」，或粘贴带 BT v1 信息哈希的 `magnet:` 链接并点击「解析磁力」。
2. 在文件列表中选择要下载的文件。默认全选，按 Ctrl 或 Shift 可多选。磁力取得元数据后，仍选中任务时会打开文件列表，也可点击「选择文件」。
3. 磁力卡在等待元数据时，可选中任务并点「补充种子…」。程序验证本地种子与磁力任务的哈希，匹配后用种子打开文件列表。哈希不匹配会保留原任务。
4. 点击「开始下载」。列表显示进度、下载速度、上传速度以及连接数和做种者数量。可暂停、继续、移除任务或打开任务目录。每个任务使用独立的 `BT-*` 子目录，移除任务会保留下载文件。
5. 运行时点「诊断…」可查询节点列表、做种者数、对端暂不允许请求的节点数和合计下载速度。需要额外找节点时可以为公开种子勾选「补充公开 Tracker」。公开 Tracker 默认关闭。
6. 默认在下载完成后停止做种。勾选「下载完成后做种」时，分享率达到 1 或最多 60 分钟后停止。下载过程中也可能上传数据。

BT 页的 HTTP 代理用于 HTTP(S) 请求，包括 HTTP(S) Tracker。节点连接、DHT 和 UDP Tracker 使用直连。磁力元数据和正文下载都依赖可用节点。仅包含 BT v2 哈希的输入不在此版本支持范围内。

开始运行后，达到启动等待时限仍拿不到元数据或正文时，任务会暂停并显示「启动超时」。排队和选文件时间不计入。点击「继续」可重试。关闭应用会停止任务并保留已下载文件，下载队列不会跨重启恢复。

## 设置

| 设置 | 用途和默认值 |
| --- | --- |
| 默认下载目录 | 输入完整路径或点击「浏览…」。保存后自动填入 JM 和 BT 页。留空时 JM 使用 `%USERPROFILE%\Downloads\xiaoluJMDownloader`，BT 使用其 `BT` 子目录。 |
| JM 默认代理 | 留空直连。只填主机和端口时会补上 `http://`。 |
| BT 默认 HTTP 代理 | 留空直连。 |
| JM 单次请求超时 | 默认 20 秒。 |
| BT Tracker 请求超时 | 默认 20 秒。 |
| BT 启动等待 | 默认 180 秒。 |

点击「保存设置」后，新任务会采用保存值，已添加任务保留添加时的设置。下载页可以临时修改代理和保存位置。设置存于 `%LOCALAPPDATA%\xiaoluJMDownloader\settings.json`，升级时会继续读取原设置。旧版已保存的 30 秒等待不会被新默认值覆盖。

## 从源码运行

环境为 Windows x64、Python 3.13（含 Tkinter）。从 aria2 官方发布下载 Windows x64 版，解压后将 `aria2c.exe` 及随附文件放入 `src/aria2/`，也可将 aria2 加入 PATH。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src/gui.py
```

构建时安装 `pyinstaller==6.22.3`，在仓库根目录执行以下命令。构建完成后将 aria2 及其随附许可文件放入 `dist/xiaoluJMDownloader/aria2/`。

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python.exe -m PyInstaller xiaoluJMDownloader.spec
```

## 使用到的开源项目

| 项目 | 用途 |
| --- | --- |
| [JMComic-Crawler-Python](https://github.com/hect0x7/JMComic-Crawler-Python) | JM 元数据、图片下载和解码。 |
| [aria2 1.37.0](https://github.com/aria2/aria2/releases/tag/release-1.37.0) | 独立 BT 引擎，应用通过本地 JSON-RPC 控制任务。发行包包含上游许可文件。 |
| [CPython](https://github.com/python/cpython) / [Tcl/Tk](https://www.tcl-lang.org/) | Python 运行时和 Tkinter 桌面界面。 |
| [Pillow](https://github.com/python-pillow/Pillow) | 图片格式转换。 |
| [pyzipper](https://github.com/danifus/pyzipper) / [PyCryptodome](https://github.com/Legrandin/pycryptodome) | ZIP 写入、AES 加密和相关密码学操作。 |
| [curl_cffi](https://github.com/lexiforest/curl_cffi)、[commonX](https://pypi.org/project/commonX/)、[PyYAML](https://github.com/yaml/pyyaml) | JM 下载所用的传递依赖。 |
| [CFFI](https://github.com/python-cffi/cffi)、[pycparser](https://github.com/eliben/pycparser)、[certifi](https://github.com/certifi/python-certifi) | 底层接口、解析和证书包。 |
| [PyInstaller](https://github.com/pyinstaller/pyinstaller) | 生成 Windows 便携发行版。 |

运行依赖的版本见 `requirements.txt`。第三方组件由各自的许可证约束。aria2 对应的上游源码见 [release-1.37.0](https://github.com/aria2/aria2/tree/release-1.37.0)。
