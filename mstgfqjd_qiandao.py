#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 公众号:哆啦a梦的藏宝箱
# TG频道:https://t.me/TLtoulu
# cron: 17 8 * * *
"""
MISTINE蜜丝婷官方旗舰店签到

接口  ：GET https://h5.youzan.com/wscump/checkin/checkinV2.json、/wscump/integral/user_points.json 等（明文 HTTPS + access_token）
说明  ：个人中心每日签到；先取个人中心账户昵称脱敏后作显示名（取不到回退括号序号）；
        重复执行安全：先查今日状态，已签到则跳过写接口；成功后只读查询当前蜜糖余额。
入口  ：微信小程序「MISTINE蜜丝婷官方旗舰店」→ 个人中心 / 会员中心 → 签到
依赖  ：Python 3 标准库（无第三方包）

环境变量
--------
MSTGFQJD_LINGPAI      必填。签到令牌（access_token），多账号用 @ 或 # 分割
MSTGFQJD_CHAOSHI      可选。单次请求超时（秒），默认 20
MSTGFQJD_YANCHI_ZUIXIAO  可选。账号间最小随机延迟（秒），默认 2
MSTGFQJD_YANCHI_ZUIDA    可选。账号间最大随机延迟（秒），默认 5
SDJ_WIDTH             可选。输出宽度（40、80 等）；未设置时依次取 COLUMNS、终端宽度、80
COLUMNS               可选。SDJ_WIDTH 未设置时的输出宽度

自动更新
--------
python3 mstgfqjd_qiandao.py --update          # 有新版就下载替换
python3 mstgfqjd_qiandao.py --check           # 只检查不写入
python3 mstgfqjd_qiandao.py --update --force  # 版本号相同也强制覆盖

青龙用法：把本文件放到脚本目录，定时任务填 `task mstgfqjd_qiandao.py`
"""

import http.client
import importlib.util
import json
import os
import random
import re
import shutil
import stat
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request


def friendly_error(e):
    """把异常翻成用户看得懂的中文；日志不出现异常类名、SSL、urlopen 等英文技术文本。"""
    if isinstance(e, urllib.error.HTTPError):
        return '网络请求失败（HTTP {}）'.format(e.code)
    text = str(e or '').strip()
    low = text.lower()
    if isinstance(e, TimeoutError) or 'timed out' in low or 'timeout' in low:
        return '网络超时'
    if 'ssl' in low or 'certificate' in low:
        return '网络连接异常'
    if isinstance(e, (urllib.error.URLError, ConnectionError)):
        return '网络连接失败'
    if text and re.search(r'[\u4e00-\u9fff]', text):
        return text
    return '操作失败'

__version__ = '1.0.4'

# 更新源：全仓固定，不由脚本自定义
UPDATE_REPO = 'Doraemon-6/doraemon-ql'
UPDATE_BRANCH = 'main'
REPO_WEB_URL = 'https://github.com/{}.git'.format(UPDATE_REPO)
RAW_BASE = 'https://raw.githubusercontent.com/{}/{}/'.format(UPDATE_REPO, UPDATE_BRANCH)
VERSION_URL = RAW_BASE + 'version.json'
NOTICE_URL = RAW_BASE + 'notice.json'


def script_name_from_path(path):
    """从脚本路径取注册表节点名；兼容青龙编辑器的 .swap 临时运行文件。"""
    stem = os.path.splitext(os.path.basename(path))[0]
    if stem.endswith('.swap'):
        stem = stem[:-5]
    return stem


# 脚本自身位置
SCRIPT_PATH = os.path.abspath(__file__)
SCRIPT_DIR = os.path.dirname(SCRIPT_PATH)
SCRIPT_NAME = script_name_from_path(SCRIPT_PATH)
NOTICE_FLAG = os.path.join(SCRIPT_DIR, '.notice_version')


def _env_int(name, default):
    """读取整数环境变量；解析失败回落默认值。"""
    raw = os.getenv(name, '')
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return default


# 业务常量：MISTINE蜜丝婷官方旗舰店（wx024f5d27da57ed9a，有赞 kdt_id=42788083）
API_BASE = 'https://h5.youzan.com'
APP_ID = 'wx024f5d27da57ed9a'
KDT_ID = '42788083'
USER_VERSION = '2.251.7.101'
MINI_VERSION = '145'
TIMEOUT = max(1, _env_int('MSTGFQJD_CHAOSHI', 20))
INSTALL_TIMEOUT = 180
DELAY_MIN = max(1, _env_int('MSTGFQJD_YANCHI_ZUIXIAO', 2))
DELAY_MAX = max(DELAY_MIN, _env_int('MSTGFQJD_YANCHI_ZUIDA', 5))
_width = _env_int('SDJ_WIDTH', 0) or _env_int('COLUMNS', 0)
if not _width:
    _width = getattr(shutil.get_terminal_size((80, 24)), 'columns', 80)
WIDTH = max(24, min(int(_width), 120))

# 抓包记录 1761 的会话跟踪值：只用于 Extra-Data，不是凭据；token 只从环境变量读取
EXTRA_SID = 'YZ1584226408673759232YZ4Wb2sPsi'
EXTRA_UUID = 'ju0fYyf410lLzMg1797750606854'
EXTRA_FTIME = 1797750606852

PATH_INFO = '/wscump/checkin/check-in-info.json'
PATH_ACTIVITY = '/wscump/checkin/get_activity_by_yzuid_v2.json'
PATH_CHECKIN = '/wscump/checkin/checkinV2.json'
PATH_USER = '/wscuser/membercenter/global.json'
PATH_POINTS = '/wscump/integral/user_points.json'
POINTS_NAME = '蜜糖'
USER_ADAPTOR_COMPONENTS = (
    'text,title,store,search,feature_video_search,coupon,cube_v3,notice,groupon,'
    'points_goods,goods,goods_recommend,tag_list_top,tag_list_left,ump_seckill'
)

WECHAT_UA = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 '
    'MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI '
    'MiniProgramEnv/Windows WindowsWechat/WMPF WindowsWechat(0x63090a13) '
    'UnifiedPCWindowsWechat(0xf254210b) XWEB/26318'
)
TOKEN_RE = re.compile(r'^[0-9A-Za-z_-]{16,128}$')
VERSION_RE = re.compile(r"^__version__\s*=\s*['\"]([^'\"]+)['\"]", re.MULTILINE)

# 依赖清单：与文件头、requirements.txt 保持一致（本脚本只用标准库）
REQUIRED_DEPS = {}
OPTIONAL_DEPS = {}


# ---------------------------------------------------------------------------
# 输出原语
# ---------------------------------------------------------------------------

def paint(text, code):
    """仅在终端上色；重定向到文件或 NO_COLOR 时返回原文。"""
    if os.getenv('NO_COLOR') or not sys.stdout.isatty():
        return text
    return '\033[{}m{}\033[0m'.format(code, text)


def say(text=''):
    """唯一输出入口：每行保留 1 个前导空格并立即刷新。"""
    print(' ' + str(text), flush=True)


def _char_width(ch):
    if unicodedata.combining(ch):
        return 0
    if unicodedata.east_asian_width(ch) in ('W', 'F'):
        return 2
    return 1


def dwidth(text):
    """计算终端显示宽度。"""
    return sum(_char_width(ch) for ch in str(text))


def cut(text, width):
    """按显示宽度截断，不追加省略号。"""
    limit = int(width)
    if limit <= 0:
        return ''
    out, used = [], 0
    for ch in str(text):
        cw = _char_width(ch)
        if used + cw > limit:
            break
        out.append(ch)
        used += cw
    return ''.join(out)


def pad(text, width, align='left'):
    """按显示宽度补齐或截断。"""
    s = cut(text, width)
    fill = ' ' * max(0, int(width) - dwidth(s))
    return fill + s if align == 'right' else s + fill


def fit(text, width):
    """放入指定宽度；放不下就截断。"""
    return cut(text, width)


def section(title):
    """分段标题：▸ 标题（取代横线分隔，手机与电脑显示一致）。"""
    say(paint('▸ ' + cut(str(title), WIDTH - 4), '1'))


def account_label(index):
    """账号兜底序号统一用括号数字：(1)、(2)…；不再使用带圈数字。"""
    return '({})'.format(index)


def sanitize(text, token=None):
    """日志/错误信息中抹掉令牌。"""
    s = str(text)
    if token:
        s = s.replace(str(token), '****')
    return s


def mask_account_name(raw):
    """账户名脱敏后用于展示；空值返回空串，原始值不落日志。"""
    s = str(raw or '').strip()
    if not s:
        return ''
    if s.isdigit():
        if len(s) >= 11:
            return s[:3] + '****' + s[-4:]
        if len(s) >= 2:
            return s[0] + '****' + s[-1]
        return '****'
    if len(s) == 1:
        return '*'
    if len(s) == 2:
        return s[0] + '*'
    return s[0] + '***' + s[-1]


# ---------------------------------------------------------------------------
# 配置解析
# ---------------------------------------------------------------------------

def parse_tokens():
    """读取令牌列表，支持 @ 与 # 分割，保序去重。"""
    raw = os.getenv('MSTGFQJD_LINGPAI', '').strip()
    if not raw:
        return []
    out, seen = [], set()
    for part in re.split(r'[@#&]', raw):
        t = part.strip().strip('"').strip("'")
        if not t or t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out


def build_headers():
    """请求头集中生成；只有跟踪字段，无签名/加密。"""
    extra = {
        'is_weapp': 1,
        'sid': EXTRA_SID,
        'version': USER_VERSION,
        'client': 'weapp',
        'bizEnv': 'wsc',
        'uuid': EXTRA_UUID,
        'ftime': EXTRA_FTIME,
    }
    return {
        'user-agent': WECHAT_UA,
        'xweb_xhr': '1',
        'content-type': 'application/json',
        'extra-data': json.dumps(extra, ensure_ascii=False, separators=(',', ':')),
        'accept': '*/*',
        'sec-fetch-site': 'cross-site',
        'sec-fetch-mode': 'cors',
        'sec-fetch-dest': 'empty',
        'referer': 'https://servicewechat.com/{}/{}/page-frame.html'.format(APP_ID, MINI_VERSION),
    }


def build_user_headers():
    """个人中心账户信息接口的请求头，按抓包记录 1514 构造。"""
    extra = {
        'sid': EXTRA_SID,
        'version': USER_VERSION,
        'clientType': 'weapp-miniprogram',
        'client': 'weapp',
        'bizEnv': '',
    }
    return {
        'user-agent': WECHAT_UA,
        'app-mode': 'default',
        'page-path': '[object Undefined]',
        'xweb_xhr': '1',
        'content-type': 'application/json',
        'extra-data': json.dumps(extra, ensure_ascii=False, separators=(',', ':')),
        'accept': '*/*',
        'sec-fetch-site': 'cross-site',
        'sec-fetch-mode': 'cors',
        'sec-fetch-dest': 'empty',
        'referer': 'https://servicewechat.com/{}/{}/page-frame.html'.format(APP_ID, MINI_VERSION),
    }


def build_user_params(token):
    """个人中心账户信息接口的 query，按抓包记录 1514 构造。"""
    return {
        'kdt_id': KDT_ID,
        'app_id': APP_ID,
        'access_token': token,
        'kdtId': KDT_ID,
        'version': USER_VERSION,
        'onlineKdtId': KDT_ID,
        'adaptorComponents': USER_ADAPTOR_COMPONENTS,
    }


# ---------------------------------------------------------------------------
# HTTP 层
# ---------------------------------------------------------------------------

def http_json(method, path, headers, body=None):
    """返回 (状态码, 解析后的 json 或 None, 原始文本)。HTTP 错误也读响应体。"""
    data = None
    req_headers = dict(headers or {})
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        if not any(k.lower() == 'content-type' for k in req_headers):
            req_headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(path, data=data, headers=req_headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            status = resp.getcode()
            raw = resp.read()
    except urllib.error.HTTPError as e:
        status = e.code
        try:
            raw = e.read()
        except Exception:
            raw = b''
        text = raw.decode('utf-8', 'replace')
        try:
            parsed = json.loads(text)
        except Exception:
            parsed = None
        return status, parsed, text
    except Exception as e:
        return 0, None, friendly_error(e)
    text = raw.decode('utf-8', 'replace')
    try:
        parsed = json.loads(text)
    except Exception:
        parsed = None
    return status, parsed, text


class ApiError(Exception):
    pass


def request_api(path, params, headers, token):
    """有赞统一响应 {code,msg,data} -> data；失败抛 ApiError。"""
    url = '{}{}?{}'.format(API_BASE.rstrip('/'), path, urllib.parse.urlencode(params))
    status, parsed, text = http_json('GET', url, headers)
    if status == 0:
        raise ApiError('网络异常：{}'.format(cut(sanitize(text, token), 120)))
    if status in (401, 424):
        raise ApiError('HTTP {} 令牌失效，请重新获取'.format(status))
    if status != 200:
        raise ApiError('HTTP {}：{}'.format(status, cut(sanitize(text.replace('\n', ' '), token), 80)))
    if not isinstance(parsed, dict):
        raise ApiError('返回非 JSON 对象：{}'.format(cut(sanitize(text, token), 80)))
    if parsed.get('code') != 0:
        msg = parsed.get('msg') or parsed.get('message') or '未知错误'
        raise ApiError('业务码 {}：{}'.format(parsed.get('code'), sanitize(msg, token)))
    data = parsed.get('data')
    if not isinstance(data, dict):
        raise ApiError('返回 data 字段异常')
    return data


# ---------------------------------------------------------------------------
# 依赖、公告、通知
# ---------------------------------------------------------------------------

def _pip_install(name):
    cmds = [
        [sys.executable, '-m', 'pip', 'install', name],
        [sys.executable, '-m', 'pip', 'install', '--user', name],
    ]
    for cmd in cmds:
        try:
            say('… 正在安装依赖：{}'.format(name))
            r = subprocess.run(cmd, timeout=INSTALL_TIMEOUT)
            if r.returncode == 0:
                return True
        except FileNotFoundError:
            say('✗ 未找到 pip，请手动安装依赖：{}'.format(name))
            return False
        except Exception as e:
            say('✗ 安装依赖 {} 失败：{}'.format(name, friendly_error(e)))
            return False
    return False


def ensure_deps():
    """启动时检查依赖：缺必选自动安装并复验；缺可选警告后继续。"""
    for module, package in REQUIRED_DEPS.items():
        if importlib.util.find_spec(module) is not None:
            continue
        name = package or module
        if not _pip_install(name):
            say('✗ 必选依赖缺失且安装失败：{}'.format(name))
            return False
        if importlib.util.find_spec(module) is None:
            say('✗ 依赖 {} 安装后仍无法导入'.format(name))
            return False
    for module, package in OPTIONAL_DEPS.items():
        if importlib.util.find_spec(module) is None and package:
            say('… 可选依赖缺失：{}（继续运行）'.format(package or module))
    return True


def notify(title, content):
    """青龙环境通知；本地无 notify 模块时静默降级，失败只警告。"""
    try:
        from notify import send
    except ImportError:
        return
    except Exception as e:
        say('通知未发送：{}'.format(friendly_error(e)))
        return
    try:
        send(title, content)
    except Exception as e:
        say('通知未发送：{}'.format(friendly_error(e)))


# ---------------------------------------------------------------------------
# 自更新
# ---------------------------------------------------------------------------

def parse_version(value):
    """三段数字版本 -> 元组；非法抛 ValueError。"""
    s = str(value).strip()
    if not re.match(r'^\d+\.\d+\.\d+$', s):
        raise ValueError('非法版本号：{}'.format(s))
    return tuple(int(x) for x in s.split('.'))


def extract_version(text):
    """从脚本文本中取模块级 __version__。"""
    m = VERSION_RE.search(text or '')
    return m.group(1) if m else None


def _cache_bust(url):
    """给 raw.githubusercontent.com 地址加时间戳，绕过 CDN 旧缓存。"""
    sep = '&' if '?' in url else '?'
    return '{}{}t={}'.format(url, sep, int(time.time() * 1000))


META_FETCH_ATTEMPTS = 2  # version.json / notice.json 这类元数据：重试次数
META_FETCH_TIMEOUT = 3   # 元数据单次超时（秒）；脚本本体下载仍走默认 TIMEOUT
META_FETCH_BUDGET = 5    # 元数据单次抓取的总墙钟预算（秒），各阶段超时不叠加


def fetch_text_url(url, attempts=15, timeout=TIMEOUT, budget=None):
    """自更新/公告用的轻量文本请求；校验长度并用 Range 断点续传，避免半包。"""
    request_url = _cache_bust(url)
    base_headers = {
        'User-Agent': 'Mozilla/5.0',
        'Cache-Control': 'no-cache',
        'Accept-Encoding': 'identity',
    }
    parts = []
    received = 0
    expected = None
    last_error = None
    deadline = None if budget is None else time.monotonic() + budget
    for attempt in range(attempts):
        if deadline is not None:
            remain = deadline - time.monotonic()
            if remain <= 0.2:
                break
            attempt_timeout = min(timeout, remain)
        else:
            attempt_timeout = timeout
        before = received
        headers = dict(base_headers)
        if received:
            headers['Range'] = 'bytes={}-'.format(received)
        req = urllib.request.Request(request_url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=attempt_timeout) as resp:
                status = resp.getcode()
                skip = 0
                if status == 200:
                    if received:
                        parts = []
                        received = 0
                    expected = _int_or_none(resp.headers.get('Content-Length'))
                elif status == 206:
                    content_range = resp.headers.get('Content-Range') or ''
                    match = re.match(r'bytes\s+(\d+)-(\d+)/(\d+)', content_range)
                    if match:
                        start = int(match.group(1))
                        expected = int(match.group(3))
                        if start > received:
                            raise IOError('续传起点异常：{} > {}'.format(start, received))
                        skip = max(0, received - start)
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    if skip:
                        if len(chunk) <= skip:
                            skip -= len(chunk)
                            continue
                        chunk = chunk[skip:]
                        skip = 0
                    parts.append(chunk)
                    received += len(chunk)
            if expected is None or received >= expected:
                return b''.join(parts).decode('utf-8')
            last_error = IOError('下载不完整：{}/{} 字节'.format(received, expected))
        except urllib.error.HTTPError as e:
            if e.code == 416 and received:
                return b''.join(parts).decode('utf-8')
            last_error = e
        except http.client.IncompleteRead as e:
            if e.partial:
                parts.append(e.partial)
                received += len(e.partial)
            last_error = e
        except Exception as e:
            last_error = e
            if received == 0 and isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)):
                break
        if attempt < attempts - 1:
            time.sleep(0.2 if received > before else min(2, attempt + 1) * 0.5)
    raise last_error or IOError('下载失败')


def check_update(write=True, force=False):
    """检查并可选安装更新；返回 0 最新/成功，1 校验失败，2 更新源不可用。"""
    display = '检查更新：{}'.format(REPO_WEB_URL)
    say(fit(display, WIDTH - 1))

    try:
        remote_registry = json.loads(fetch_text_url(VERSION_URL, attempts=META_FETCH_ATTEMPTS, timeout=META_FETCH_TIMEOUT, budget=META_FETCH_BUDGET))
        if not isinstance(remote_registry, dict):
            raise ValueError('version.json 不是对象')
        node = remote_registry.get(SCRIPT_NAME)
        if not isinstance(node, dict):
            raise ValueError('version.json 缺少脚本节点 {}'.format(SCRIPT_NAME))
        remote_version = str(node.get('version', ''))
        remote_url = node.get('url', '')
        remote_tuple = parse_version(remote_version)
        local_tuple = parse_version(__version__)
    except Exception as e:
        say('✗ 更新源不可用：{}'.format(cut(friendly_error(e), WIDTH - 1)))
        return 2

    if remote_tuple <= local_tuple and not force:
        say('✓ 已是最新版本 {}'.format(__version__))
        return 0

    if remote_tuple > local_tuple:
        say('↑ 发现新版本：{} → {}'.format(__version__, remote_version))
    else:
        say('… 强制覆盖：{} → {}'.format(__version__, remote_version))

    if not write:
        say('… 仅检查，不写入（使用 --update 更新）')
        return 0

    if not isinstance(remote_url, str) or not remote_url.startswith(('http://', 'https://')):
        say('✗ 更新源不可用：version.json 的 url 异常')
        return 2
    remote_script = ''
    downloaded_version = None
    for attempt in range(3):
        try:
            remote_script = fetch_text_url(remote_url)
        except Exception as e:
            say('✗ 更新源不可用：下载失败 {}'.format(cut(friendly_error(e), WIDTH - 1)))
            return 2
        downloaded_version = extract_version(remote_script)
        if downloaded_version == remote_version:
            break
        if attempt < 2:
            time.sleep(1.0)

    if downloaded_version != remote_version:
        say('✗ 下载文件版本标记与 version.json 不一致，保留原文件')
        return 1

    tmp_path = SCRIPT_PATH + '.tmp'
    bak_path = SCRIPT_PATH + '.bak'
    replaced = False
    try:
        with open(tmp_path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(remote_script)
        shutil.copy2(SCRIPT_PATH, bak_path)
        os.replace(tmp_path, SCRIPT_PATH)
        replaced = True
        mode = stat.S_IMODE(os.stat(SCRIPT_PATH).st_mode)
        os.chmod(SCRIPT_PATH, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        say('✓ 更新完成：{}'.format(remote_version))
        return 0
    except Exception as e:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        if replaced and os.path.exists(bak_path):
            try:
                shutil.copy2(bak_path, SCRIPT_PATH)
            except OSError:
                pass
        say('✗ 写入更新失败：{}，已保留原文件'.format(cut(friendly_error(e), WIDTH - 1)))
        return 1


def render_notice_line(line):
    """轻量 Markdown -> 纯文本：去标题井号、列表转中圆点、去粗体、链接转文本(地址)。"""
    s = str(line).strip()
    if not s:
        return ''
    s = re.sub(r'^#{1,6}\s*', '', s)
    s = re.sub(r'^[-*+]\s+', '· ', s)
    s = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1 (\2)', s)
    s = s.replace('**', '').replace('__', '')
    return s


def show_notice():
    """公告：失败/异常/空内容静默跳过；同版本不重复展示。"""
    try:
        obj = json.loads(fetch_text_url(NOTICE_URL, attempts=META_FETCH_ATTEMPTS, timeout=META_FETCH_TIMEOUT, budget=META_FETCH_BUDGET))
        if not isinstance(obj, dict):
            return
        content = obj.get('content')
        version = obj.get('version')
        if not isinstance(content, str) or not content.strip() or version in (None, ''):
            return
        version = str(version)
        try:
            with open(NOTICE_FLAG, 'r', encoding='utf-8') as f:
                if f.read().strip() == version:
                    return
        except Exception:
            pass
    except Exception:
        return

    section('公告')
    last_blank = False
    for raw in content.splitlines():
        line = render_notice_line(raw)
        if not line.strip():
            if not last_blank:
                say('')
            last_blank = True
            continue
        last_blank = False
        say('   ' + cut(line, WIDTH - 5))
    try:
        with open(NOTICE_FLAG, 'w', encoding='utf-8') as f:
            f.write(version)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 签到业务
# ---------------------------------------------------------------------------

def polite_sleep(label, low, high):
    """随机等待并打印当前时长。"""
    seconds = random.uniform(low, high)
    say('… {}，等待 {:.1f} 秒'.format(label, seconds))
    time.sleep(seconds)


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def fetch_points(token):
    """查询当前可用蜜糖余额；失败返回 None，不影响签到结果。"""
    query = urllib.parse.urlencode({'app_id': APP_ID, 'kdt_id': KDT_ID, 'access_token': token})
    url = '{}{}?{}'.format(API_BASE.rstrip('/'), PATH_POINTS, query)
    try:
        status, parsed, _ = http_json('GET', url, build_headers())
    except Exception:
        return None
    if status != 200 or not isinstance(parsed, dict) or parsed.get('code') != 0:
        return None
    data = parsed.get('data')
    if not isinstance(data, dict):
        return None
    return _int_or_none(data.get('current_points'))


def _reward_text(data):
    names = []
    for item in data.get('list') or []:
        if not isinstance(item, dict):
            continue
        infos = item.get('infos') if isinstance(item.get('infos'), dict) else {}
        title = infos.get('title') or item.get('title') or ''
        if title:
            names.append(str(title))
    return '、'.join(names) if names else (str(data.get('desc') or '') or '签到成功')


def _result(index, ok, status, signed=False, already=False, continues=None, reward='', reason='', elapsed=0.0, after_error='', name='', points=None):
    return {
        'index': index,
        'name': name or '',
        'ok': bool(ok),
        'status': status,
        'signed': bool(signed),
        'already': bool(already),
        'continues': continues,
        'reward': reward,
        'reason': reason,
        'elapsed': round(float(elapsed), 2),
        'after_error': after_error,
        'points': points,
    }


def account_display(r):
    """汇总、失败原因、通知统一使用的账号显示名；无脱敏名称时回退括号序号。"""
    return r.get('name') or account_label(r.get('index', 0))


def attach_points(result, token):
    """给成功账号补查蜜糖余额；查询失败保持 points=None。"""
    polite_sleep('请求间隔', 1, 3)
    points = fetch_points(token)
    if points is not None:
        result['points'] = points
        say('    当前{} {}'.format(POINTS_NAME, points))
    return result


def fetch_account_name(token):
    """读取个人中心账户名并脱敏；接口失败或字段缺失返回空串，不影响签到。"""
    try:
        data = request_api(PATH_USER, build_user_params(token), build_user_headers(), token)
    except Exception:
        return ''
    user = data.get('user')
    if not isinstance(user, dict):
        return ''
    return mask_account_name(user.get('nickName'))


def _run_account(token, index, ctx=None):
    """单账号签到：解析活动 -> 查状态 -> 未签才写 -> 复查；返回统一字典。"""
    started = time.time()
    if not TOKEN_RE.match(token or ''):
        return _result(index, False, '失败', reason='令牌格式异常，请重新获取（应为 16 到 128 位字母、数字、下划线或短横线）')
    name = ''
    headers = build_headers()
    try:
        info = request_api(PATH_INFO, {'app_id': APP_ID, 'kdt_id': KDT_ID, 'access_token': token}, headers, token)
        checkin_id = _int_or_none(info.get('checkInId'))
        if checkin_id is None or checkin_id <= 0:
            raise ApiError('活动 ID 异常：{}'.format(info.get('checkInId')))

        polite_sleep('请求间隔', 1, 3)
        name = fetch_account_name(token)
        if ctx is not None:
            _live_header(name, index, ctx)

        polite_sleep('请求间隔', 1, 3)
        activity = request_api(
            PATH_ACTIVITY,
            {'checkinId': checkin_id, 'app_id': APP_ID, 'kdt_id': KDT_ID, 'access_token': token},
            headers,
            token,
        )
        if activity.get('isOpen') is False:
            return _result(index, False, '未开放', reason='签到活动未开放（isOpen=false）', elapsed=time.time() - started, name=name)
        continues = _int_or_none(activity.get('continuesDay'))
        if activity.get('isCheckin') is True:
            result = _result(index, True, '已签到', already=True, continues=continues, elapsed=time.time() - started, name=name)
            return attach_points(result, token)

        polite_sleep('请求间隔', 1, 3)
        reward = request_api(
            PATH_CHECKIN,
            {'checkinId': checkin_id, 'app_id': APP_ID, 'kdt_id': KDT_ID, 'access_token': token},
            headers,
            token,
        )
        if reward.get('success') is False:
            return _result(index, False, '失败', continues=continues, reason=str(reward.get('desc') or reward.get('msg') or '签到接口返回 success=false'), elapsed=time.time() - started, name=name)
        reward_name = _reward_text(reward)

        after = None
        after_error = ''
        try:
            polite_sleep('请求间隔', 1, 3)
            after = request_api(
                PATH_ACTIVITY,
                {'checkinId': checkin_id, 'app_id': APP_ID, 'kdt_id': KDT_ID, 'access_token': token},
                headers,
                token,
            )
        except Exception as e:
            after_error = sanitize(friendly_error(e), token)
        after_cont = _int_or_none(after.get('continuesDay')) if isinstance(after, dict) else None
        result = _result(index, True, '签到成功', signed=True, continues=after_cont, reward=reward_name, elapsed=time.time() - started, after_error=after_error, name=name)
        return attach_points(result, token)
    except ApiError as e:
        return _result(index, False, '失败', reason=sanitize(friendly_error(e), token), elapsed=time.time() - started, name=name)
    except Exception as e:
        return _result(index, False, '失败', reason=sanitize(friendly_error(e), token), elapsed=time.time() - started, name=name)


def _live_header(name, index, ctx):
    """实时打印账号标题（每个账号一次）。"""
    if ctx.get('header'):
        return
    ctx['header'] = True
    say(paint('▸ {}'.format(name or account_label(index)), '1'))


def _live_result(result):
    """实时打印单账号签到结果行。"""
    if result.get('ok'):
        say('   签到：{}'.format(_result_text(result)))
    else:
        say('   签到：失败（{}）'.format(_result_text(result)))


def run_account(token, index):
    """单账号签到入口：账号名取到即打印标题，完成后立即打印结果。"""
    ctx = {'header': False}
    result = _run_account(token, index, ctx)
    if not ctx.get('header'):
        _live_header(result.get('name') or '', index, ctx)
    _live_result(result)
    return result


def _result_text(r):
    if r.get('ok'):
        if r.get('signed'):
            text = r.get('reward') or '签到成功'
            return text + ('（复查未成功）' if r.get('after_error') else '')
        if r.get('already'):
            return '今日已签到，无需重复'
        return '完成'
    return r.get('reason') or '未知错误'


def print_summary(results, elapsed):
    """排版汇总；只做输出，不发请求。返回 (成功数, 失败数)。"""
    good = [r for r in results if r.get('ok')]
    bad = [r for r in results if not r.get('ok')]
    avail = WIDTH - 1
    section('运行汇总（共 {} 个账号，用时 {:.1f} 秒）'.format(len(results), elapsed))
    if WIDTH >= 60:
        w_idx, w_st, w_cont, w_pts = 12, 10, 8, 8
        w_res = avail - (w_idx + w_st + w_cont + w_pts + 8)

        def row(a, b, c, d, e):
            return '  '.join([pad(a, w_idx), pad(b, w_st), pad(c, w_cont), pad(d, w_pts), pad(e, w_res)])

        say(row('账号', '状态', '连续签到', '蜜糖', '结果'))
        for r in results:
            cont = '{} 天'.format(r.get('continues')) if r.get('continues') is not None else '-'
            points = str(r.get('points')) if r.get('points') is not None else '-'
            say(row(account_display(r), r.get('status', '-'), cont, points, _result_text(r)))
    else:
        for r in results:
            cont = '{} 天'.format(r.get('continues')) if r.get('continues') is not None else '-'
            say(cut('{} {} · 连续 {}'.format(account_display(r), r.get('status', '-'), cont), avail))
            prefix = '    结果：'
            result_text = _result_text(r)
            if r.get('points') is not None:
                result_text = '蜜糖 {} · {}'.format(r.get('points'), result_text)
            say(prefix + cut(result_text, max(1, avail - dwidth(prefix))))
    if bad:
        say('')
        say('失败原因')
        for r in bad:
            prefix = '{}：'.format(account_display(r))
            say(prefix + cut(sanitize(r.get('reason') or '未知错误'), max(1, avail - dwidth(prefix))))
    say(fit('成功 {} 个，失败 {} 个，用时 {:.1f} 秒'.format(len(good), len(bad), elapsed), avail))
    return len(good), len(bad)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main():
    if not ensure_deps():
        return 1

    args = sys.argv[1:]
    if '--update' in args or '-u' in args:
        return check_update(write=True, force='--force' in args)
    if '--check' in args:
        return check_update(write=False)

    check_update(write=True)   # 失败不阻塞
    show_notice()              # 失败静默

    tokens = parse_tokens()
    if not tokens:
        say('✗ 未配置环境变量 MSTGFQJD_LINGPAI')
        return 1

    started = time.time()
    results = []
    for i, token in enumerate(tokens, start=1):
        if i == 1:
            polite_sleep('首个账号前', 1, 3)
        else:
            polite_sleep('账号间隔', DELAY_MIN, DELAY_MAX)
        try:
            results.append(run_account(token, i))
        except Exception as e:
            results.append(_result(i, False, '失败', reason=sanitize(friendly_error(e), token)))

    elapsed = time.time() - started
    ok_count, bad_count = print_summary(results, elapsed)
    lines = ['成功 {} 个，失败 {} 个，用时 {:.1f} 秒'.format(ok_count, bad_count, elapsed)]
    for r in results:
        if not r.get('ok'):
            lines.append('账号{}：{}'.format(account_display(r), r.get('reason') or '未知错误'))
    notify('MISTINE蜜丝婷官方旗舰店签到', '\n'.join(lines))
    return 0 if ok_count else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say('… 已手动中断')
        sys.exit(130)
