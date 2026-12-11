import json
import os
import ntpath
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit


DEFAULTS = {
    'download_dir': '',
    'jm_proxy': '',
    'bt_proxy': '',
    'ph_proxy': '',
    'ph_timeout': 30,
    'pixiv_proxy': '',
    'pixiv_timeout': 30,
    'jm_timeout': 20,
    'bt_tracker_timeout': 20,
    'bt_start_timeout': 180,
}

def is_reserved_name(name):
    return (name.endswith(('.', ' ')) or any(ord(char) < 32 or char in '<>:"/\\|?*' for char in name)
            or re.fullmatch(r'(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])', name.split('.')[0].rstrip(), re.I) is not None)


def validate_save_name(value):
    name = (value or '').strip()
    if name and (is_reserved_name(name) or len(name.encode('utf-16-le')) // 2 > 250):
        raise ValueError('保存名过长或包含 Windows 禁用字符、保留名称或末尾句点。')
    return name


def normalize_proxy(value, schemes):
    value = value.strip()
    if not value:
        return ''
    if '://' not in value:
        value = 'http://' + value
    example = 'http://127.0.0.1:7897'
    error = f'请输入有效的代理地址，例如 {example}。'
    try:
        parsed = urlsplit(value)
        if (parsed.scheme in schemes and parsed.hostname and parsed.port
                and parsed.path in ('', '/') and not parsed.query and not parsed.fragment
                and not any(char.isspace() or ord(char) < 32 for char in value)):
            return value
    except ValueError:
        pass
    if schemes == ('http',):
        error = f'BT 请填写 HTTP 代理地址，例如 {example}。'
    raise ValueError(error)


def validate_settings(values):
    directory = values['download_dir'].strip()
    if directory:
        path = Path(os.path.expandvars(directory)).expanduser()
        if not path.is_absolute() or '\x00' in str(path):
            raise ValueError('请填写默认下载目录的完整路径。')
        if path.exists() and not path.is_dir():
            raise ValueError('默认下载目录指向了文件，请选择文件夹。')
        directory = str(path)
    result = {
        'download_dir': directory,
        'jm_proxy': normalize_proxy(values['jm_proxy'], ('http', 'https', 'socks5', 'socks5h')),
        'bt_proxy': normalize_proxy(values['bt_proxy'], ('http',)),
        'ph_proxy': normalize_proxy(values['ph_proxy'], ('http', 'https', 'socks5', 'socks5h')),
        'pixiv_proxy': normalize_proxy(values['pixiv_proxy'], ('http', 'https', 'socks5', 'socks5h')),
    }
    for key in ('jm_timeout', 'bt_tracker_timeout', 'bt_start_timeout', 'ph_timeout', 'pixiv_timeout'):
        value = str(values[key]).strip()
        if not value.isascii() or not value.isdecimal() or len(value) > 4 or not 1 <= int(value) <= 3600:
            raise ValueError('超时时间须为 1–3600 秒之间的整数。')
        result[key] = int(value)
    return result


def settings_path():
    base = Path(os.environ.get('LOCALAPPDATA') or Path.home())
    return base / 'xiaoluJMDownloader' / 'settings.json'


def load_settings():
    try:
        saved = json.loads(settings_path().read_text(encoding='utf-8'))
        if isinstance(saved, dict):
            return validate_settings({**DEFAULTS, **saved})
    except (OSError, ValueError, AttributeError, RecursionError):
        pass
    return DEFAULTS.copy()


def save_settings(values):
    settings = validate_settings(values)
    target = settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=target.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(settings, output, ensure_ascii=False, indent=2)
            output.close()
            temporary.replace(target)
        finally:
            output.close()
            temporary.unlink(missing_ok=True)
    return settings
