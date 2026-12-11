import argparse
import getpass
from preferences import validate_save_name
import os
import re
import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from random import sample
from urllib.parse import urlsplit

from PIL import Image

class TaskInterrupted(RuntimeError):
    pass


def check_control(control):
    if control is not None and control.is_cancelled:
        raise TaskInterrupted(control.reason)


class RequestGuard:
    def __init__(self, control, notify, timeout=20):
        self.control, self.notify = control, notify
        self.timeout = timeout
        self.timeouts = 0
        self.lock = threading.Lock()

    def wrap(self, request):
        if getattr(request, '_xiaolu_guard', False):
            return request
        def guarded(*args, **kwargs):
            check_control(self.control)
            kwargs['timeout'] = self.timeout
            try:
                result = request(*args, **kwargs)
            except Exception as exc:
                # curl 超时码 28；同时兼容 Python TimeoutError。
                if isinstance(exc, TimeoutError) or getattr(exc, 'code', None) == 28:
                    with self.lock:
                        self.timeouts += 1
                        self.notify(f'请求超时 {self.timeouts}/3（单次上限 {self.timeout} 秒）')
                        if self.timeouts >= 3:
                            self.control.cancel('请求累计超时 3 次，任务已自动中断')
                    check_control(self.control)
                raise
            check_control(self.control)
            return result
        guarded._xiaolu_guard = True
        return guarded


def make_zip(source, target, password, progress=None, control=None):
    import pyzipper
    files = sorted(p for p in source.rglob('*') if p.is_file())
    if not files:
        raise RuntimeError('没有下载到图片，未生成 ZIP')
    handle, filename = tempfile.mkstemp(dir=target.parent, suffix='.zip.part')
    os.close(handle)
    temporary = Path(filename)
    try:
        kwargs = dict(compression=pyzipper.ZIP_DEFLATED)
        if password:
            kwargs['encryption'] = pyzipper.WZ_AES
        with pyzipper.AESZipFile(temporary, 'w', **kwargs) as archive:
            if password:
                archive.setpassword(password.encode('utf-8'))
            for index, path in enumerate(files, 1):
                check_control(control)
                archive.write(path, path.relative_to(source).as_posix())
                if progress:
                    progress("压缩", index, len(files))
        with pyzipper.AESZipFile(temporary) as archive:
            if password:
                archive.setpassword(password.encode('utf-8'))
            if archive.testzip() is not None:
                raise RuntimeError('压缩包校验失败')
        check_control(control)
        # Publish without replacing an existing archive.
        if os.name == 'nt':
            temporary.rename(target)
        else:
            os.link(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def select_chapters(spec, count):
    """按列表顺序使用从 1 开始的序号；返回去重并排序后的零基索引。"""
    if spec is None or spec.strip().lower() == 'all':
        return list(range(count))
    selected = set()
    for token in spec.replace('，', ',').split(','):
        match = re.fullmatch(r'\s*([0-9]+)(?:\s*-\s*([0-9]+))?\s*', token)
        if not match:
            raise ValueError('章节格式应为 all、1,3 或 2-5')
        start = int(match[1])
        end = int(match[2] or match[1])
        if start < 1 or end < start or end > count:
            raise ValueError(f'章节序号超出范围，共 {count} 章')
        selected.update(range(start - 1, end))
    return sorted(selected)


def jm_lookup_option(proxy, request_timeout, *, retry_times=5):
    import jmcomic
    return jmcomic.JmOption.construct({
        'log': False,
        'client': {'retry_times': retry_times,
                   'postman': {'meta_data': {'timeout': request_timeout,
                                            'proxies': {'http': proxy, 'https': proxy} if proxy else {}}}},
    })


def list_chapters(album_id, proxy='', notify=print, *, request_timeout=20):
    import jmcomic
    aid = str(album_id).strip().upper().removeprefix('JM')
    if not re.fullmatch(r'[0-9]+', aid):
        raise ValueError('ID 必须是数字')
    option = jm_lookup_option(proxy, request_timeout)
    with jmcomic.new_downloader(option) as downloader:
        album = downloader.client.get_album_detail(aid)
        rows = [(index, str(photo.id), photo.name) for index, photo in enumerate(album, 1)]
    for index, pid, title in rows:
        notify(f'{index}. [章节 ID {pid}] {title}')
    return rows


@dataclass(frozen=True)
class AlbumPreview:
    identifier: str
    title: str
    authors: tuple[str, ...]
    tags: tuple[str, ...]
    chapters: int
    pages: int
    description: str
    cover: Image.Image | None


def draw_album(client, excluded):
    import jmcomic
    constants = jmcomic.JmMagicConstants
    latest = client.categories_filter(1, constants.TIME_ALL, constants.CATEGORY_ALL,
                                      constants.ORDER_BY_LATEST)
    newest_id = max((int(identifier) for identifier in latest.iter_id()), default=0)
    if newest_id < 1:
        raise ValueError('JM 暂时未返回最新作品，无法确定抽选范围。')

    # The public catalogue has a pagination cap, so draw from its ID range instead.
    skip = set(excluded)
    for number in sample(range(1, newest_id + 1), min(12, newest_id)):
        identifier = str(number)
        if identifier in skip:
            continue
        try:
            album = client.get_album_detail(identifier, allow_redirect=False)
        except jmcomic.MissingAlbumPhotoException:
            continue
        if album.album_id == identifier and album.series_id in ('0', '', identifier):
            return album
    raise ValueError('本轮没有抽到可用作品。请点击「再抽一次」。')


def preview_album(album_id, proxy='', *, request_timeout=20, excluded=()):
    """Look up a JM album ID or draw a work across the accessible catalogue."""
    import jmcomic
    option = jm_lookup_option(proxy, request_timeout, retry_times=2)
    with jmcomic.new_downloader(option) as downloader:
        client = downloader.client
        album = draw_album(client, excluded) if album_id is None else client.get_album_detail(album_id)
        cover = None
        try:
            cover_url = jmcomic.JmcomicText.get_album_cover_url(album.album_id)
            with client.get_decoded_image(cover_url, decode_image=False) as image:
                image.thumbnail((200, 260))
                cover = image.convert('RGB')
        except (jmcomic.JmcomicException, OSError, ValueError, Image.DecompressionBombError):
            # The metadata still supports queueing when the cover server is unavailable.
            pass
        return AlbumPreview(str(album.album_id), album.name, tuple(album.authors), tuple(album.tags),
                            len(album), album.page_count, album.description, cover)


def download(album_id, destination, proxy='', password='', notify=print, image_format='jpg',
             progress=None, chapters=None, control=None, *, save_name=None,
             pack_zip=True, delete_original=False, request_timeout=20):
    """下载单个漫画，返回 ZIP 或图片目录。只有 ZIP 校验并保存后才可清理原目录。"""
    aid = str(album_id).strip().upper().removeprefix('JM')
    if not re.fullmatch(r'[0-9]+', aid):
        raise ValueError('ID 必须是数字或 JM 加数字')
    if proxy:
        parsed = urlsplit(proxy)
        if parsed.scheme not in ('http', 'https', 'socks5', 'socks5h') or not parsed.hostname or not parsed.port:
            raise ValueError('代理地址需要协议、主机和端口')
    if not str(destination).strip():
        raise ValueError('保存位置不能为空')
    folder = Path(destination).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    image_format = image_format.lower()
    if image_format not in ('png', 'jpg'):
        raise ValueError('图片格式必须是 png 或 jpg')
    aid = str(int(aid))
    name = validate_save_name(save_name) or aid
    source = folder / name
    target = folder / f'{name}.zip'
    if os.path.lexists(source) or (pack_zip and os.path.lexists(target)):
        raise FileExistsError(f'“{name}”的保存目标已存在，请修改保存名或位置')
    # Claim the directory before downloading so cleanup only targets this task's own directory.
    owned_directory = None
    if pack_zip and delete_original:
        source.mkdir()
        owned_directory = source.lstat()
    import jmcomic
    config = {
        'log': False,
        'dir_rule': {'base_dir': str(source), 'rule': 'Bd / Pid'},
        'download': {'threading': {'image': 5, 'photo': 2}, 'image': {'suffix': '.' + image_format}},
        'client': {'retry_times': 5, 'postman': {'meta_data': {'timeout': request_timeout, 'proxies': {'http': proxy, 'https': proxy} if proxy else {}}}},
    }
    notify(f'[{aid}] 正在下载')
    control = control or jmcomic.DownloadControl()
    guard = RequestGuard(control, notify, request_timeout)
    chapter_numbers = {}

    class ChapterOption(jmcomic.JmOption):
        def build_jm_client(self, **kwargs):
            client = super().build_jm_client(**kwargs)
            original = client.request_with_retry
            def guarded_request(request, *args, **kw):
                return original(guard.wrap(request), *args, **kw)
            client.request_with_retry = guarded_request
            return client

        def decide_image_save_dir(self, photo, ensure_exists=True):
            path = source / str(chapter_numbers[str(photo.id)])
            if ensure_exists:
                path.mkdir(parents=True, exist_ok=True)
            return str(path)

    option = ChapterOption.construct(config)
    class ProgressDownloader(jmcomic.JmDownloader):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.completed = 0
            self.total = 0
            self.progress_lock = threading.Lock()

        def download_by_album_detail(self, album):
            indices = select_chapters(chapters, len(album))
            photos = [album[index] for index in indices]
            chapter_numbers.update((str(photo.id), index + 1) for index, photo in zip(indices, photos))
            notify(f'[{aid}] 已选择 {len(photos)}/{len(album)} 章：' + ','.join(str(index + 1) for index in indices))
            # 预先读取所选章节详情，使图片进度总数只包含所选章节。
            for index, photo in enumerate(photos, 1):
                self.raise_if_cancelled()
                self.client.check_photo(photo)
                notify(f'[{aid}] 读取章节详情 {index}/{len(photos)}')
            self.total = sum(len(photo) for photo in photos)
            album.save_path = self.option.dir_rule.decide_album_root_dir(album)
            self.before_album(album)
            self.execute_on_condition(
                iter_objs=photos,
                apply=self.download_by_photo_detail,
                count_batch=self.option.decide_photo_batch_count(album),
                level=jmcomic.JmRuntime.LEVEL_PHOTO,
            )
            self.after_album(album)

        def before_album(self, album):
            super().before_album(album)
            if progress:
                progress('下载', 0, self.total)

        def after_image(self, image, img_save_path):
            super().after_image(image, img_save_path)
            with self.progress_lock:
                self.completed += 1
                if progress:
                    progress('下载', self.completed, max(self.total, self.completed))

    jmcomic.download_album(aid, option, downloader=ProgressDownloader, control=control)
    check_control(control)
    # 上游保留 GIF 原格式；这里统一成所选格式，动图取第一帧。
    from PIL import Image
    files = sorted(p for p in source.rglob('*') if p.is_file())
    if not files:
        raise RuntimeError('没有下载到图片')
    for index, path in enumerate(files, 1):
        check_control(control)
        converted = path.with_suffix('.' + image_format)
        with Image.open(path) as image:
            actual = image.format
            expected = 'JPEG' if image_format == 'jpg' else 'PNG'
            if actual != expected:
                temporary = path.with_name(path.name + '.convert')
                try:
                    if image_format == 'jpg':
                        rgba = image.convert('RGBA')
                        canvas = Image.new('RGB', image.size, 'white')
                        canvas.paste(rgba, mask=rgba.getchannel('A'))
                        canvas.save(temporary, 'JPEG', quality=95)
                    else:
                        image.convert('RGBA').save(temporary, 'PNG')
                    os.replace(temporary, converted)
                finally:
                    temporary.unlink(missing_ok=True)
        if converted != path and converted.exists():
            path.unlink()
        if progress:
            progress('格式处理', index, len(files))
    check_control(control)
    if pack_zip:
        notify(f'[{aid}] 正在压缩与校验')
        make_zip(source, target, password, progress, control)
        if owned_directory is not None and not control.is_cancelled:
            try:
                if source.resolve() != source or not os.path.samestat(source.lstat(), owned_directory):
                    raise OSError('下载目录已改变')
                shutil.rmtree(source)
            except OSError:
                notify(f'[{aid}] ZIP 已保存，但未能完全删除原图片目录，请检查：{source}')
    else:
        target = source
    notify(f'[{aid}] 完成：{target}')
    return target


def main():
    parser = argparse.ArgumentParser(description='JM 下载与 ZIP 打包工具')
    parser.add_argument('ids', nargs='+', help='漫画 ID，支持多个')
    parser.add_argument('-o', '--output', help='保存目录（下载时必填）')
    parser.add_argument('--proxy', default='', help='例如 http://127.0.0.1:7890')
    parser.add_argument('--encrypt', action='store_true', help='交互输入 ZIP 密码')
    parser.add_argument('--format', choices=['png', 'jpg'], default='jpg', help='图片格式，默认 jpg；动图取第一帧')
    parser.add_argument('--chapters', default='all', help='章节序号：all（默认）、1,3 或 2-5')
    parser.add_argument('--save-name', default='', help='自定义单个任务的保存主名，留空使用 ID')
    parser.add_argument('--list-chapters', action='store_true', help='只列出章节，不下载')
    args = parser.parse_args()
    if args.chapters != 'all' and len(args.ids) != 1:
        parser.error('选择章节时请只填写一个漫画 ID')
    if args.save_name and len(args.ids) != 1:
        parser.error('自定义保存名时请只填写一个漫画 ID')
    if not args.list_chapters and not args.output:
        parser.error('下载时需要 -o 保存目录')
    password = ''
    if args.encrypt and not args.list_chapters:
        password = getpass.getpass('ZIP 密码：')
        if not password or password != getpass.getpass('再次输入密码：'):
            parser.error('密码不能为空且两次输入必须一致')
    def show_progress(stage, completed, total):
        ratio = min(completed / total, 1) if total else 0
        width = 24
        bar = '#' * int(ratio * width) + '-' * (width - int(ratio * width))
        print(f'\r{stage} [{bar}] {completed}/{total} {ratio:.0%}', end='\n' if completed == total else '', flush=True)

    failed = False
    for aid in dict.fromkeys(args.ids):
        try:
            if args.list_chapters:
                list_chapters(aid, args.proxy)
            else:
                download(aid, args.output, args.proxy, password, image_format=args.format,
                         progress=show_progress, chapters=args.chapters, save_name=args.save_name)
        except Exception as exc:
            failed = True
            if isinstance(exc, ValueError):
                print(f'\n{aid}: {exc}')
                continue
            if isinstance(exc, FileExistsError):
                print(f'\n{aid}: {exc}')
                continue
            print(f'\n{aid}: 失败（{type(exc).__name__}），请检查 ID、网络、代理与磁盘。已下载文件保留。')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
