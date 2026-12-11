"""PixivPy client, artwork lookup and original image downloads."""
import os
import re
import tempfile
import threading
import time
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from PIL import Image
from pixivpy3 import AppPixivAPI
from pixivpy3.utils import PixivError

from downloader import select_chapters
from preferences import validate_save_name


OAUTH_CALLBACK = 'https://app-api.pixiv.net/web/v1/users/auth/pixiv/callback'
OAUTH_TOKEN_URL = 'https://oauth.secure.pixiv.net/auth/token'


class PixivFailure(RuntimeError):
    pass


class PixivAuthRequired(PixivFailure):
    pass


class DownloadCancelled(RuntimeError):
    pass


def pixiv_login():
    verifier = token_urlsafe(32)
    challenge = urlsafe_b64encode(sha256(verifier.encode('ascii')).digest()).decode('ascii').rstrip('=')
    parameters = {'client': 'pixiv-android', 'code_challenge': challenge, 'code_challenge_method': 'S256'}
    return f'https://app-api.pixiv.net/web/v1/login?{urlencode(parameters)}', verifier


def pixiv_authorization_code(value):
    value = value.strip()
    try:
        has_query = value.startswith(('code=', 'state='))
        if '://' in value:
            parsed = urlsplit(value)
            if parsed._replace(query='', fragment='').geturl() not in (OAUTH_CALLBACK, 'pixiv://account/login'):
                raise ValueError
            value = parsed.query
            has_query = True
        if has_query:
            codes = parse_qs(value, keep_blank_values=True).get('code', [])
            value = codes[0] if len(codes) == 1 else ''
        if re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,2048}', value):
            return value
    except ValueError:
        pass
    raise ValueError('请粘贴 Pixiv 登录回调链接或其中的 code。')


def pixiv_id(value, kind):
    value = value.strip()
    if re.fullmatch(r'[0-9]+', value) and value.strip('0'):
        return value.lstrip('0')
    try:
        url = urlsplit(value if '://' in value else f'https://{value}')
        if (url.scheme in ('http', 'https') and url.netloc.lower() in ('pixiv.net', 'www.pixiv.net')):
            path = r'/(?:[a-z]{2}/)?' + kind + r'/([0-9]+)(?:/.*)?'
            match = re.fullmatch(path, url.path, re.I)
            if match and match[1].strip('0'):
                return match[1].lstrip('0')
    except ValueError:
        pass
    label = '作品链接或作品 ID' if kind == 'artworks' else '画师主页链接或用户 ID'
    raise ValueError(f'请输入有效的 Pixiv {label}。')


@dataclass(frozen=True)
class Artwork:
    identifier: str
    title: str
    author: str
    kind: str
    pages: int
    preview: str

    @classmethod
    def from_api(cls, entry):
        images = entry.get('image_urls') or {}
        return cls(str(entry['id']), entry.get('title') or str(entry['id']),
                   (entry.get('user') or {}).get('name') or '—',
                   entry.get('type', ''), int(entry.get('page_count') or 1),
                   images.get('medium') or images.get('square_medium') or images.get('large') or '')

    @property
    def is_downloadable(self):
        return self.kind in ('illust', 'manga')


def check_status(response):
    status = response.status_code
    if status == 401:
        raise PixivAuthRequired('Pixiv 授权已失效，请重新导入授权。')
    if status == 403:
        raise PixivFailure('Pixiv 拒绝访问（403）。请检查账号的作品访问权限或网络代理。')
    if status == 404:
        raise PixivFailure('Pixiv 未找到这项内容（404）。')
    if status == 429:
        wait = response.headers.get('Retry-After', '')
        detail = f'请等待 {wait} 秒后重试。' if wait.isascii() and wait.isdigit() else '请稍后重试。'
        raise PixivFailure('Pixiv 请求过于频繁（429）。' + detail)
    if not 200 <= status < 300:
        raise PixivFailure(f'Pixiv 请求失败（HTTP {status}）。')


class PixivAPI(AppPixivAPI):
    def requests_call(self, method, url, headers=None, params=None, data=None, stream=False):
        try:
            response = super().requests_call(method, url, headers, params, data, stream)
        except PixivError as exc:
            raise PixivFailure('无法连接 Pixiv，请检查网络、代理和请求超时。') from exc
        if url == OAUTH_TOKEN_URL and response.status_code in (400, 401):
            response.close()
            if data and data.get('grant_type') == 'authorization_code':
                raise PixivAuthRequired('Pixiv 拒绝兑换授权码。请重新打开网页登录，再粘贴最新的回调链接。')
            raise PixivAuthRequired('Pixiv 无法使用此授权，请检查或重新导入 refresh_token。')
        try:
            check_status(response)
        except PixivFailure:
            response.close()
            raise
        return response

    def parse_result(self, response):
        try:
            result = super().parse_result(response)
        except PixivError as exc:
            raise PixivFailure('Pixiv 返回了无法读取的数据，请检查代理或稍后重试。') from exc
        finally:
            response.close()
        if not isinstance(result, dict) or result.get('error'):
            raise PixivFailure('Pixiv 未返回所需内容，请检查作品是否存在以及当前账号的访问权限。')
        return result


@dataclass(frozen=True)
class Connection:
    proxy: str
    timeout: int

    @property
    def proxies(self):
        return {'http': self.proxy, 'https': self.proxy} if self.proxy else {}


class PixivAccount:
    """Keep refresh and access tokens in memory and serialize token renewal."""

    def __init__(self):
        self.lock = threading.Lock()
        self.token = ''
        self.access = ''
        self.user_id = ''
        self.expires_at = 0

    def authorize(self, api, refresh_token=None):
        with self.lock:
            if refresh_token is None and self.access and time.monotonic() < self.expires_at:
                api.set_auth(self.access)
                api.user_id = self.user_id
                return
            token = self.token if refresh_token is None else refresh_token
            if not token:
                raise PixivAuthRequired('请先在 Pixiv 页进行网页登录或导入授权。')
            try:
                result = api.auth(refresh_token=token)
                expiry = max(0, int(result['response'].get('expires_in') or result.get('expires_in') or 3600) - 60)
                user_id = str(api.user_id)
                if not api.access_token or not user_id.isascii() or not user_id.isdigit() or user_id == '0':
                    raise ValueError('invalid auth response')
            except (PixivError, KeyError, TypeError, ValueError) as exc:
                raise PixivAuthRequired('Pixiv 授权失败，请检查 refresh_token。') from exc
            self._store(user_id, api.access_token, api.refresh_token or token, expiry)

    def accept_login(self, result):
        try:
            tokens = result.get('response') or result
            user_id = str(tokens['user']['id'])
            access, refresh = tokens['access_token'], tokens['refresh_token']
            expiry = max(0, int(tokens.get('expires_in') or 3600) - 60)
            if not (re.fullmatch(r'[1-9][0-9]*', user_id)
                    and isinstance(access, str) and access
                    and isinstance(refresh, str) and refresh):
                raise ValueError
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise PixivAuthRequired('Pixiv 的授权响应缺少令牌或用户信息。请重新发起网页登录。') from exc
        with self.lock:
            self._store(user_id, access, refresh, expiry)
        return user_id

    def _store(self, user_id, access, refresh, expiry):
        self.token = refresh
        self.access = access
        self.user_id = user_id
        self.expires_at = time.monotonic() + expiry

    def refresh_token(self):
        with self.lock:
            return self.token

    def invalidate(self, access):
        with self.lock:
            if access == self.access:
                self.expires_at = 0


class PixivClient:
    def __init__(self, account, connection):
        self.account = account
        self.connection = connection
        self.api = PixivAPI(timeout=connection.timeout, proxies=connection.proxies, allow_redirects=False)
        self.api.requests.trust_env = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.api.requests.close()

    def authorize(self, token):
        self.account.authorize(self.api, token)
        return self.api.user_id

    def exchange_login(self, code, verifier):
        result = self.api.parse_result(self.api.requests_call(
            'POST', OAUTH_TOKEN_URL,
            headers={'User-Agent': 'PixivIOSApp/7.13.3 (iOS 14.6; iPhone13,2)',
                     'App-OS': 'ios', 'App-OS-Version': '14.6'},
            data={'grant_type': 'authorization_code', 'client_id': self.api.client_id,
                  'client_secret': self.api.client_secret, 'code': code, 'code_verifier': verifier,
                  'redirect_uri': OAUTH_CALLBACK, 'include_policy': 'true'}))
        return self.account.accept_login(result)

    def request(self, method, **params):
        for attempt in range(2):
            self.account.authorize(self.api)
            if method == 'user_bookmarks_illust' and not params['user_id']:
                params['user_id'] = self.api.user_id
            try:
                return getattr(self.api, method)(**params)
            except PixivAuthRequired:
                self.account.invalidate(self.api.access_token)
                if attempt:
                    raise

    def detail(self, identifier):
        result = self.request('illust_detail', illust_id=identifier)
        if not isinstance(result.get('illust'), dict):
            raise PixivFailure('无法读取作品详情。')
        return result['illust']

    def listing(self, method, params, cursor):
        args = dict(params)
        if cursor:
            args.update(cursor)
        result = self.request(method, **args)
        works = result.get('illusts')
        if not isinstance(works, list):
            raise PixivFailure('无法读取 Pixiv 作品列表。')
        next_params = self.api.parse_qs(result.get('next_url')) or {}
        pagination = {key: next_params[key] for key in ('offset', 'max_bookmark_id')
                      if isinstance(next_params.get(key), str)
                      and re.fullmatch(r'[0-9]+', next_params[key])}
        return [Artwork.from_api(work) for work in works], pagination if pagination != cursor else {}

    def media(self, url):
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.netloc != 'i.pximg.net':
            raise PixivFailure('Pixiv 返回了不可用的图片地址。')
        try:
            response = self.api.requests.get(
                url, headers={'Referer': 'https://www.pixiv.net/'},
                timeout=self.connection.timeout, proxies=self.connection.proxies,
                stream=True, allow_redirects=False)
        except requests.RequestException as exc:
            raise PixivFailure('无法连接 Pixiv 图片服务器，请检查网络和代理。') from exc
        try:
            check_status(response)
        except PixivFailure:
            response.close()
            raise
        return response

    def thumbnail(self, url):
        content = BytesIO()
        with self.media(url) as response:
            for chunk in response.iter_content(65536):
                if content.tell() + len(chunk) > 4 * 1024 * 1024:
                    raise PixivFailure('缩略图过大。')
                content.write(chunk)
        with Image.open(content) as image:
            image.thumbnail((216, 156))
            return image.convert('RGB')

    def download(self, artwork, pages, folder, name, cancel, progress):
        check_cancel(cancel)
        detail = self.detail(artwork.identifier)
        check_cancel(cancel)
        if detail.get('type') not in ('illust', 'manga'):
            raise PixivFailure('当前支持插画与漫画原图。')
        count = int(detail.get('page_count') or 1)
        indices = selected_pages(pages, count)
        if count == 1:
            urls = [(detail.get('meta_single_page') or {}).get('original_image_url')]
        else:
            urls = [(page.get('image_urls') or {}).get('original')
                    for page in (detail.get('meta_pages') or [])]
        if any(index >= len(urls) or not urls[index] for index in indices):
            raise PixivFailure('Pixiv 未提供所选页的原图地址。')
        name = validate_save_name(name) or artwork.identifier
        folder.mkdir(parents=True, exist_ok=True)
        output = folder / name if count > 1 else folder
        if count > 1:
            output.mkdir()
        for position, index in enumerate(indices, 1):
            check_cancel(cancel)
            url = urls[index]
            suffix = Path(urlsplit(url).path).suffix.lower()
            if suffix not in ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif'):
                raise PixivFailure('无法识别 Pixiv 原图格式。')
            filename = f'{index + 1:03d}{suffix}' if count > 1 else f'{name}{suffix}'
            target = output / filename
            if os.path.lexists(target):
                raise FileExistsError
            with self.media(url) as response:
                save_image(response, target, cancel)
            progress(position, len(indices))
        return output if count > 1 else target


def selected_pages(spec, count):
    try:
        return select_chapters(spec.strip() or 'all', count)
    except ValueError:
        raise ValueError(f'请输入 1 到 {count} 之间的页码，例如 1,3-5，或留空下载全部。') from None


def check_cancel(cancel):
    if cancel.is_set():
        raise DownloadCancelled()


def save_image(response, target, cancel):
    if os.path.lexists(target):
        raise FileExistsError
    if not response.headers.get('Content-Type', '').lower().startswith(('image/', 'application/octet-stream')):
        raise PixivFailure('Pixiv 图片服务器未返回图像数据。')
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.pixiv-', suffix='.part', delete=False) as output:
            temporary = Path(output.name)
            try:
                for chunk in response.iter_content(65536):
                    check_cancel(cancel)
                    output.write(chunk)
            except requests.RequestException as exc:
                raise PixivFailure('接收原图时连接中断，请检查网络和代理。') from exc
            if not output.tell():
                raise PixivFailure('Pixiv 返回了空图片。')
        check_cancel(cancel)
        # Windows rename fails if another task has already claimed the destination.
        temporary.rename(target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
