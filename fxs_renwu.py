# 公众号:哆啦a梦的藏宝箱
# TG频道:https://t.me/TLtoulu
# cron: 5 8 * * *
"""
粉象生活每日任务（象币中心 + 粉象天天乐）

接口  ：POST https://api.fenxianglife.com/njia/rewardPoints/V2/scoreIndex
        GET  https://api.fenxianglife.com/njia/rewardPoints/scoreTask?version=7.2.6&platform=android
        POST https://fenxiang-lottery-api.fenxianglife.com/fenxiang-lottery/home/data/V2
说明  ：运行即执行已确认可自动的签到、奖码任务与领奖，重复执行幂等（已移除只读模式）；
       默认在可提现余额达到最低额且已绑定提现账号时自动提交提现；加 --no-withdraw 可跳过自动提现。
入口  ：粉象生活 App（com.n_add.android，7.2.6）→ 我的 → 象币中心；首页底部 Tab「天天乐」（分现金）
依赖  ：无（仅标准库）

环境变量（普通字符串，不是 JSON；多账号用 @ 或 # 分割）
--------
FXS_CONFIG      推荐（单个环境变量，普通文本块，不是 JSON）。值直接粘贴 Hook「环境变量模式」整段文本（FXS_TOKEN=... / FXS_H5_TOKEN=... / FXS_UID=... / FXS_DID=... / FXS_FINGER=），脚本自动识别字段；也支持 Hook 命令行、query 文本。多账号可用空行或 --- 分隔多个块。配置后忽略下面的拆分变量和凭据文件。
FXS_TOKEN       必填（环境变量来源；与凭据文件二选一，环境变量优先）。获取：Hook 弹窗「复制配置」的 token，或 GET https://api.fenxianglife.com/njia/users/info 响应 data.token；原生接口签名/请求头 token；多账号用 @ 或 # 分割
FXS_H5_TOKEN    必填（环境变量来源）。获取：同一弹窗的 h5token，或 GET https://api.fenxianglife.com/njia/users/info 响应 data.h5token；多账号与 FXS_TOKEN 按顺序配对
FXS_UID         必填（环境变量来源）。获取：同一弹窗的 uid，或 GET https://api.fenxianglife.com/njia/users/info 响应 data.userInfo.id；多账号按顺序配对
FXS_DID         必填（环境变量来源）。获取：同一弹窗/原生请求头 did（H5 URL query 的 did）；格式 njia<uuid>；多账号可只填 1 个复用，填多个按顺序配对
FXS_FINGER      可选。本地配置，无需接口获取。H5 设备指纹；留空按 md5("fx:"+did) 派生；只填 1 个时所有账号复用
FXS_CONFIG_FILE 可选。凭据文件路径（绝对路径或相对脚本目录）；未设置任何凭据环境变量时读取；未设置则默认脚本同目录 fx_token.json。文件支持 JSON（对象/数组）、FXS_* 键值行、Hook 的 --token 命令行样式、token=...&h5token=... query 形式；获取：Hook 弹窗「复制配置」另存，或从手机 Android/data/com.n_add.android/files/fx_token.json 复制到脚本机/青龙容器。
FXS_DELAY_MIN   可选。本地配置，无需接口获取。最小随机延迟（秒），默认 2
FXS_DELAY_MAX   可选。本地配置，无需接口获取。最大随机延迟（秒），默认 5
FXS_TIMEOUT     可选。本地配置，无需接口获取。单次请求超时（秒），默认 20
FXS_WITHDRAW_TYPES 可选。自动提现的类型，默认 12,5（12=推广佣金，5=活动奖励）；仅支持这两个值
FXS_NO_WITHDRAW  可选。本地配置，无需接口获取。设为 1/true/yes/on 时跳过自动提现（等同 --no-withdraw）
QL_DB           可选。本地配置，无需接口获取。青龙面板 SQLite 数据库路径；默认 ${QL_DIR:-/ql}/data/db/database.sqlite，仅在文件存在（青龙容器内运行）时启用备注同步

签名接口
----------------
FXS_SIGN_API_BASE 可选。签名接口根地址，默认 https://api.tfapi.cn
FXS_SIGN_API_KEY  可选。签名接口 Bearer API Key；仅当 Worker 设了 REQUIRE_AUTH 强制鉴权时必填
FXS_SIGN_TIMEOUT  可选。单次签名接口请求超时（秒），默认 10


自动更新
--------
python3 fxs_renwu.py --update
python3 fxs_renwu.py --check
python3 fxs_renwu.py --update --force

青龙用法：按青龙面板规范，定时任务命令只填 `task fxs_renwu.py`（不附加任何执行/提现参数）；凭据与开关全部放在面板「环境变量」：新增一个 FXS_CONFIG，值粘贴 Hook「环境变量模式」整段文本（FXS_TOKEN=... 等，多账号可用 @/# 或空行/--- 分隔）；或分别配置 FXS_TOKEN / FXS_H5_TOKEN / FXS_UID / FXS_DID；或把 Hook 输出的凭据文件放到脚本同目录 fx_token.json（也可用 FXS_CONFIG_FILE 指定路径）。每次运行都会执行签到/任务/领奖；需要跳过自动提现时设置环境变量 FXS_NO_WITHDRAW=1。

"""

import hashlib
import http.client
import importlib.util
import json
import os
import random
import re
import shutil
import sqlite3
import string
import subprocess
import sys
import time
import unicodedata
import uuid
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode


def friendly_error(e):
    """把异常翻成用户看得懂的中文；日志不出现异常类名、SSL、urlopen 等英文技术文本。"""
    if isinstance(e, HTTPError):
        return '网络请求失败（HTTP %s）' % e.code
    text = str(e or '').strip()
    low = text.lower()
    if isinstance(e, TimeoutError) or 'timed out' in low or 'timeout' in low:
        return '网络超时'
    if 'ssl' in low or 'certificate' in low:
        return '网络连接异常'
    if isinstance(e, (URLError, ConnectionError)):
        return '网络连接失败'
    if text and re.search(r'[\u4e00-\u9fff]', text):
        return text
    return '操作失败'

__version__ = '1.0.3'

APP_NAME = '粉象生活'
REMARK_PROJECT = APP_NAME
APP_PACKAGE = 'com.n_add.android'
APP_VERSION = '7.2.6'
VER_CODE = 726
DEFAULT_CONFIG_NAME = 'fx_token.json'
API_BASE = 'https://api.fenxianglife.com/njia'
LOTTERY_BASE = 'https://fenxiang-lottery-api.fenxianglife.com/fenxiang-lottery'
H5_VERSION = APP_VERSION
H5_HEADER_VERSION = '1.0.0'
H5_ORIGIN = 'https://m.fenxianglife.com'
H5_REFERER = 'https://m.fenxianglife.com/'
SIGN_API_DEFAULT_BASE = 'https://api.tfapi.cn'
SIGN_API_NATIVE_ALGORITHM = 'fxs_native_sign'
SIGN_API_H5_ALGORITHM = 'fxs_h5_sign'
INVITE_CODE = 'E4KMRG'

UPDATE_REPO = 'Doraemon-6/doraemon-ql'
UPDATE_BRANCH = 'main'
REPO_WEB_URL = 'https://github.com/{}.git'.format(UPDATE_REPO)
RAW_BASE = 'https://raw.githubusercontent.com/{}/{}/'.format(UPDATE_REPO, UPDATE_BRANCH)
VERSION_URL = RAW_BASE + 'version.json'
UPDATE_MIRROR_URL = 'https://cdn.jsdelivr.net/gh/{}/@{}/version.json'.format(UPDATE_REPO, UPDATE_BRANCH)
UPDATE_VERSION_URLS = (VERSION_URL, UPDATE_MIRROR_URL)
UPDATE_CHECK_TIMEOUT = 5
BRAND_HINT_LINES = (
    '公众号:哆啦a梦的藏宝箱',
    'TG频道:https://t.me/TLtoulu',
)
NOTICE_URL = RAW_BASE + 'notice.json'
NOTICE_FLAG = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.notice_version')

REQUIRED_DEPS = []
OPTIONAL_DEPS = []

USER_AGENTS = [
    'Mozilla/5.0 (Linux; Android 14; Pixel 8 Pro Build/AP2A.240805.005; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.6778.135 Mobile Safari/537.36',
    'Mozilla/5.0 (Linux; Android 14; 23127PN0CC Build/UKQ1.230804.001; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/128.0.6613.127 Mobile Safari/537.36',
    'Mozilla/5.0 (Linux; Android 13; 2211133C Build/TKQ1.221114.001; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/126.0.6478.186 Mobile Safari/537.36',
    'Mozilla/5.0 (Linux; Android 13; V2241A Build/TP1A.220624.014; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/124.0.6367.179 Mobile Safari/537.36',
    'Mozilla/5.0 (Linux; Android 12; M2102K1C Build/SKQ1.211006.001; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/122.0.6261.120 Mobile Safari/537.36',
    'Mozilla/5.0 (Linux; Android 15; Pixel 9 Build/AP3A.241105.007; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.6778.135 Mobile Safari/537.36',
]

# 已实测 notifyGetScoreEvent 上报可拿象币的事件任务（含普通/每日/分享/浏览类）。
COIN_EVENT_CODES = {
    'view_new_user_tutorial', 'browse_billion', 'copy_goods_title',
    'view_commission_order', 'watch_video', 'shareGoods', 'share_free_goods',
    'fx_wechat_subscribe', 'ruichuan_ad_daily', 'DIRECT_JUMP_94',
}
COIN_AD_CODES = {'md_advert'}
LOTTERY_NON_AUTO_IDS = {1, 3}
LOTTERY_DIRECT_FINISH_IDS = {10}
WITHDRAW_ORDER_NAMES = {12: '推广佣金', 5: '活动奖励'}
WITHDRAW_ENDPOINTS = {
    12: ('order/withdraw/v5/create', 'order/withdraw/v2/submit'),
    5: ('order/withdraw/v4/create', 'order/withdraw/submit'),
}


def _script_name():
    name = os.path.basename(os.path.abspath(__file__))
    if name.lower().endswith('.py'):
        name = name[:-3]
    if name.lower().endswith('.swap'):
        name = name[:-5]
    return name


SCRIPT_NAME = _script_name()


# ---------------------------------------------------------------------------
# 输出原语（规范 7.1）
# ---------------------------------------------------------------------------

def _calc_width():
    raw = os.environ.get('SDJ_WIDTH') or os.environ.get('COLUMNS') or ''
    try:
        w = int(str(raw).strip())
    except Exception:
        w = None
        try:
            if sys.stdout.isatty():
                # 真实终端/TTY：按当前终端宽度自适应
                w = shutil.get_terminal_size((40, 24)).columns
        except Exception:
            w = None
        if w is None:
            # 非 TTY（青龙面板/重定向日志）读不到屏幕宽度：默认 80 列（电脑完整）；手机窄屏用 SDJ_WIDTH 覆盖
            w = 80
    return max(24, min(120, w))


WIDTH = _calc_width()
OK = '✓'
BAD = '✗'
WAIT = '…'
UP = '↑'


def ensure_utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError, OSError):
            pass


def paint(text, code):
    if os.environ.get('NO_COLOR') is not None:
        return text
    try:
        tty = sys.stdout.isatty()
    except Exception:
        tty = False
    if not tty:
        return text
    return '\033[%sm%s\033[0m' % (code, text)


def say(text):
    print(' ' + str(text), flush=True)


def dwidth(text):
    w = 0
    for ch in str(text):
        w += 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1
    return w


def cut(text, width):
    s = str(text)
    if width <= 0:
        return ''
    if dwidth(s) <= width:
        return s
    out = []
    w = 0
    limit = max(0, width - 1)
    for ch in s:
        cw = 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1
        if w + cw > limit:
            break
        out.append(ch)
        w += cw
    return ''.join(out) + '…'


def pad(text, width, align='left'):
    s = str(text)
    gap = max(0, width - dwidth(s))
    if align == 'right':
        return ' ' * gap + s
    if align == 'center':
        left = gap // 2
        return ' ' * left + s + ' ' * (gap - left)
    return s + ' ' * gap


def fit(text, width):
    return pad(cut(text, width), width)


def section(title):
    """分段标题：▸ 标题（取代横线分隔，手机与电脑显示一致）。"""
    say(paint('▸ ' + str(title), '1'))


# ---------------------------------------------------------------------------
# 环境变量与账号解析（规范 5.1 / 6.1 / 6.2）
# ---------------------------------------------------------------------------

def env_int(name, default, lo=None, hi=None):
    raw = os.environ.get(name, '')
    try:
        value = int(str(raw).strip())
    except Exception:
        value = default
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def parse_settings():
    dmin = env_int('FXS_DELAY_MIN', 2, 0, 600)
    dmax = env_int('FXS_DELAY_MAX', 5, 0, 600)
    if dmax < dmin:
        dmax = dmin
    return {'delay_min': dmin, 'delay_max': dmax, 'timeout': env_int('FXS_TIMEOUT', 20, 1, 300)}


SETTINGS = parse_settings()


def _strip_outer_quotes(text):
    s = (text or '').strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        s = s[1:-1].strip()
    return s


def parse_json_accounts(raw):
    """解析 1 个或多个 JSON 值（对象/数组/逗号分隔/换行/@/#/--- 分隔）。"""
    s = _strip_outer_quotes(raw)
    decoder = json.JSONDecoder()
    values = []
    idx = 0
    n = len(s)
    while idx < n:
        while idx < n and (s[idx].isspace() or s[idx] in '@#&;,|'):
            idx += 1
        if s.startswith('---', idx):
            idx += 3
            continue
        if idx >= n:
            break
        obj, end = decoder.raw_decode(s, idx)
        values.append(obj)
        idx = end
    return values


def _flatten_json_values(values, out):
    for value in values:
        if isinstance(value, dict):
            out.append(value)
        elif isinstance(value, list):
            _flatten_json_values(value, out)
        elif isinstance(value, str):
            inner = _strip_outer_quotes(value)
            if inner[:1] in ('{', '['):
                _flatten_json_values(parse_json_accounts(inner), out)


def _split_multi(value):
    s = _strip_outer_quotes(value)
    if not s:
        return []
    parts = re.split(r'[@#&\r\n]+', s)
    out = []
    seen = set()
    for part in parts:
        part = part.strip().strip('"\'').strip()
        if not part or part in seen:
            continue
        seen.add(part)
        out.append(part)
    return out


def _normalize_account(obj, index):
    if not isinstance(obj, dict):
        raise ValueError('账号(%d) 不是对象' % index)
    token = str(obj.get('token') or obj.get('FXS_TOKEN') or '').strip()
    h5token = str(obj.get('h5token') or obj.get('FXS_H5_TOKEN') or '').strip()
    uid = str(obj.get('uid') or obj.get('FXS_UID') or '').strip()
    did = str(obj.get('did') or obj.get('FXS_DID') or '').strip()
    finger = str(obj.get('finger') or obj.get('FXS_FINGER') or '').strip()
    missing = [k for k, v in (('token', token), ('h5token', h5token), ('uid', uid), ('did', did)) if not v]
    if missing:
        raise ValueError('账号(%d) 缺少字段：%s（请检查 FXS_* 环境变量或凭据文件）' % (index, ', '.join(missing)))
    return {'index': index, 'token': token, 'h5token': h5token, 'uid': uid, 'did': did, 'finger': finger, 'display': ''}


def _dedupe_accounts(accounts):
    out = []
    seen = set()
    for acc in accounts:
        if acc['token'] in seen:
            continue
        seen.add(acc['token'])
        out.append(acc)
    for i, acc in enumerate(out, 1):
        acc['index'] = i
    return out


def _accounts_from_fields(fields):
    """由 token/h5token/uid/did/finger 字段构造账号；值支持 @/# 多账号分割。"""
    tokens = _split_multi(str(fields.get('token') or ''))
    if not tokens:
        raise ValueError('凭据缺少 token')
    h5s = _split_multi(str(fields.get('h5token') or ''))
    uids = _split_multi(str(fields.get('uid') or ''))
    dids = _split_multi(str(fields.get('did') or ''))
    fingers = _split_multi(str(fields.get('finger') or ''))
    if len(h5s) != len(tokens):
        raise ValueError('h5token 数量(%d)与 token(%d)不一致' % (len(h5s), len(tokens)))
    if len(uids) != len(tokens):
        raise ValueError('uid 数量(%d)与 token(%d)不一致' % (len(uids), len(tokens)))
    if not dids:
        raise ValueError('缺少 did')
    if len(dids) == 1:
        dids = dids * len(tokens)
    elif len(dids) != len(tokens):
        raise ValueError('did 数量必须为 1 或与 token 相同')
    if not fingers:
        fingers = [''] * len(tokens)
    elif len(fingers) == 1:
        fingers = fingers * len(tokens)
    elif len(fingers) != len(tokens):
        raise ValueError('finger 数量必须为 0、1 或与 token 相同')
    objs = []
    for i in range(len(tokens)):
        objs.append({'token': tokens[i], 'h5token': h5s[i], 'uid': uids[i], 'did': dids[i], 'finger': fingers[i]})
    accounts = [_normalize_account(o, i + 1) for i, o in enumerate(objs)]
    return _dedupe_accounts(accounts)


def _env_credentials_present():
    return any((os.environ.get(k, '') or '').strip()
               for k in ('FXS_TOKEN', 'FXS_H5_TOKEN', 'FXS_UID', 'FXS_DID'))


def _default_config_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), DEFAULT_CONFIG_NAME)


_FILE_KEY_MAP = {
    'token': 'token', 'fxs_token': 'token',
    'h5token': 'h5token', 'fxs_h5_token': 'h5token',
    'uid': 'uid', 'fxs_uid': 'uid',
    'did': 'did', 'fxs_did': 'did',
    'finger': 'finger', 'fxs_finger': 'finger',
}


def _parse_hook_text(text):
    """解析 Hook 实际输出的非 JSON 文本：命令行、KEY=VALUE 行、query。失败返回 None。"""
    s = (text or '').lstrip('\ufeff').strip()
    if not s:
        return None
    # 1) Hook 命令行：python fx_tasks.py --token "..." --h5token "..." --uid "..." --did "..."
    flags = {}
    for m in re.finditer(r'--(token|h5token|uid|did|finger)\s+(?:"([^"]*)"|\'([^\']*)\'|(\S+))', s, re.I):
        val = next((g for g in m.groups()[1:] if g is not None), '')
        flags[m.group(1).lower()] = val
    if flags.get('token'):
        return flags
    # 2) 单行 query：token=...&h5token=...&uid=...&did=...
    if '\n' not in s and '&' in s and '=' in s:
        q = parse_qs(s, keep_blank_values=True)
        fields = {}
        for k, vals in q.items():
            key = _FILE_KEY_MAP.get(k.strip().lower())
            if key and vals:
                fields[key] = vals[0]
        if fields.get('token'):
            return fields
    # 3) KEY=VALUE / export KEY=VALUE 行（整行 # 或 // 为注释）
    fields = {}
    for line in s.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or line.startswith('//'):
            continue
        if line.lower().startswith('export '):
            line = line[7:].strip()
        m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*[=:]\s*(.*)$', line)
        if not m:
            continue
        key = _FILE_KEY_MAP.get(m.group(1).lower())
        if key:
            fields[key] = _strip_outer_quotes(m.group(2))
    if fields.get('token'):
        return fields
    # 4) 单行 token=...（无 &）
    if '=' in s:
        q = parse_qs(s, keep_blank_values=True)
        fields = {}
        for k, vals in q.items():
            key = _FILE_KEY_MAP.get(k.strip().lower())
            if key and vals:
                fields[key] = vals[0]
        if fields.get('token'):
            return fields
    return None


def parse_config_text(raw, path=''):
    s = (raw or '').lstrip('\ufeff').strip()
    if not s:
        raise ValueError('凭据文件为空：%s' % (path or 'fx_token.json'))
    try:
        values = parse_json_accounts(s)
        objs = []
        _flatten_json_values(values, objs)
        if objs:
            accounts = [_normalize_account(o, i) for i, o in enumerate(objs, 1)]
            return _dedupe_accounts(accounts)
    except Exception:
        pass
    fields = _parse_hook_text(s)
    if fields:
        return _accounts_from_fields(fields)
    raise ValueError('凭据文件格式无法识别：%s（支持 JSON、KEY=VALUE、Hook 命令行、query）' % (path or 'fx_token.json'))


def _parse_env_config(raw):
    """解析单个环境变量 FXS_CONFIG 的普通文本块（不是 JSON）。"""
    s = (raw or '').strip()
    if not s:
        return []
    if s.lstrip().startswith(('{', '[')):
        raise ValueError('FXS_CONFIG 环境变量只接受 KEY=VALUE 文本，不支持 JSON；JSON 请使用凭据文件（FXS_CONFIG_FILE / fx_token.json）')
    # 青龙面板会把同名环境变量用 & 拼成一个值：多行块以「&FXS_TOKEN=」分隔，
    # 单行 query 块以「&token=」分隔；这里先还原成独立块，再交给原有解析。
    s = re.sub(r'&(?=(?:export\s+)?FXS_TOKEN\s*=)', '\n\n', s, flags=re.I)
    s = re.sub(r'&(?=(?:export\s+)?token\s*=)', '\n\n', s, flags=re.I)
    chunks = [c.strip() for c in re.split(r'(?m)^\s*---\s*$|\n\s*\n', s) if c.strip()]
    accounts = []
    for chunk in chunks:
        fields = _parse_hook_text(chunk)
        if not fields:
            raise ValueError('FXS_CONFIG 未解析到账号（需要 token/h5token/uid/did）')
        accounts.extend(_accounts_from_fields(fields))
    return _dedupe_accounts(accounts)


def parse_accounts():
    raw_cfg = (os.environ.get('FXS_CONFIG', '') or '').strip()
    if raw_cfg:
        return _parse_env_config(raw_cfg)
    if _env_credentials_present():
        fields = {
            'token': os.environ.get('FXS_TOKEN', ''),
            'h5token': os.environ.get('FXS_H5_TOKEN', ''),
            'uid': os.environ.get('FXS_UID', ''),
            'did': os.environ.get('FXS_DID', ''),
            'finger': os.environ.get('FXS_FINGER', ''),
        }
        return _accounts_from_fields(fields)
    explicit = _strip_outer_quotes(os.environ.get('FXS_CONFIG_FILE', ''))
    path = explicit or _default_config_path()
    if not os.path.exists(path):
        if explicit:
            raise ValueError('凭据文件不存在：%s' % path)
        return []
    try:
        with open(path, 'r', encoding='utf-8-sig') as f:
            raw = f.read()
    except UnicodeDecodeError:
        raise ValueError('凭据文件不是 UTF-8：%s' % path)
    except OSError as e:
        raise ValueError('凭据文件不可读：%s（%s）' % (path, friendly_error(e)))
    return parse_config_text(raw, path)


def polite_sleep():
    lo = SETTINGS['delay_min']
    hi = SETTINGS['delay_max']
    if hi <= 0:
        return
    time.sleep(random.uniform(lo, hi))


# ---------------------------------------------------------------------------
# 脱敏与格式化（规范 7.2）
# ---------------------------------------------------------------------------

def mask_mobile(mobile):
    s = str(mobile or '').strip()
    if len(s) >= 7:
        return s[:3] + '****' + s[-4:]
    if len(s) >= 3:
        return s[0] + '***' + s[-1]
    return '*' * len(s)


def mask_nickname(nickname):
    s = str(nickname or '').strip()
    if len(s) >= 3:
        return s[0] + '***' + s[-1]
    if len(s) == 2:
        return s[0] + '*'
    if len(s) == 1:
        return '*'
    return ''


def fmt(value):
    if value is None or value == '':
        return '-'
    return str(value)


# ---------------------------------------------------------------------------
# 签名与 HTTP 层（规范 6.4）
# ---------------------------------------------------------------------------

def md5hex(text):
    return hashlib.md5(text.encode('utf-8')).hexdigest()


class SignApiError(Exception):
    """远程签名接口不可用、鉴权失败或返回格式异常。"""


def _sign_api_config():
    base = (os.environ.get('FXS_SIGN_API_BASE') or SIGN_API_DEFAULT_BASE).strip().rstrip('/')
    if not base.startswith(('http://', 'https://')):
        raise SignApiError('签名接口地址配置无效（FXS_SIGN_API_BASE）')
    key = (os.environ.get('FXS_SIGN_API_KEY') or '').strip()
    return base, key, env_int('FXS_SIGN_TIMEOUT', 10, 1, 120)


def _sign_api_error_code(raw):
    try:
        obj = json.loads(raw.decode('utf-8', errors='replace'))
    except Exception:
        return ''
    code = obj.get('error') if isinstance(obj, dict) else ''
    return code if isinstance(code, str) and re.fullmatch(r'[a-z_]{1,40}', code) else ''


def _request_sign(algorithm, params, headers):
    """调用签名接口，仅返回 result.sign；不打印请求体、token 或 API Key。"""
    base, key, timeout = _sign_api_config()
    payload = json.dumps({'params': params, 'headers': headers},
                         ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    request_headers = {'Content-Type': 'application/json', 'Accept': 'application/json',
                       'User-Agent': random.choice(USER_AGENTS)}
    if key:
        request_headers['Authorization'] = 'Bearer ' + key
    req = urlrequest.Request(
        '%s/v1/algorithms/%s' % (base, algorithm), data=payload, method='POST',
        headers=request_headers)
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except HTTPError as e:
        raw = b''
        try:
            raw = e.read()
        except Exception:
            pass
        code = _sign_api_error_code(raw)
        suffix = ('：' + code) if code else ''
        if e.code in (401, 403):
            raise SignApiError('签名接口鉴权失败（HTTP %s%s），请检查 FXS_SIGN_API_KEY' % (e.code, suffix))
        if e.code == 404:
            raise SignApiError('签名接口不可用（HTTP 404%s），请确认接口已部署签名算法' % suffix)
        raise SignApiError('签名接口返回 HTTP %s%s' % (e.code, suffix))
    except (URLError, OSError, TimeoutError) as e:
        raise SignApiError('签名接口请求失败（%s）' % friendly_error(e))
    try:
        data = json.loads(raw.decode('utf-8'))
    except Exception:
        raise SignApiError('签名接口返回非 JSON 响应')
    if not isinstance(data, dict) or data.get('ok') is not True:
        code = _sign_api_error_code(raw)
        raise SignApiError('签名接口返回失败%s' % (('：' + code) if code else ''))
    if data.get('algorithm') != algorithm:
        raise SignApiError('签名接口返回的算法名不匹配')
    result = data.get('result')
    sign = result.get('sign') if isinstance(result, dict) else None
    if not isinstance(sign, str) or not re.fullmatch(r'[0-9a-f]{32}', sign):
        raise SignApiError('签名接口响应缺少合法的 result.sign')
    return sign


def compute_sign(params, headers):
    """原生接口签名：由签名接口 fxs_native_sign 计算。"""
    return _request_sign(SIGN_API_NATIVE_ALGORITHM, params, headers)


def compute_h5_sign(params, headers):
    """H5 接口签名：由签名接口 fxs_h5_sign 计算。"""
    return _request_sign(SIGN_API_H5_ALGORITHM, params, headers)


def make_headers(params, acc, h5=False, source=''):
    did = acc.get('did') or ('njia' + str(uuid.uuid4()))
    uuid_str = did[4:] if did.startswith('njia') and len(did) > 20 else str(uuid.uuid4())
    android_id = uuid.uuid5(uuid.NAMESPACE_URL, 'android_id:' + did).hex[:16]
    ts = str(int(time.time() * 1000))
    nonce = ''.join(random.choice(string.ascii_lowercase + string.digits) for _ in range(8))
    traceid = md5hex('%s/%s' % (ts, uuid.uuid4()))

    signed = {
        'traceid': traceid,
        'platform': 'android',
        'noncestr': nonce,
        'did': did,
        'timestamp': str(ts),
        'version': APP_VERSION,
        'oaid': '',
        'imei': '',
    }
    if acc.get('token'):
        signed['token'] = acc['token']
    if source:
        signed['source'] = source
    sig = compute_sign(params, signed)

    headers = dict(signed)
    headers['sign'] = sig
    device = {
        'chId': 'nplus',
        'debd': 'Xiaomi_2201122C_13',
        'debug': False,
        'did': did,
        'dml': '2201122C',
        'firm': 'Xiaomi',
        'sysver': '13',
        'verCode': VER_CODE,
    }
    headers['device'] = json.dumps(device, ensure_ascii=False, separators=(',', ':'))
    headers['pdd-risk-token'] = ''
    headers['android_id'] = android_id
    headers['meid'] = ''
    headers['serial'] = ''
    headers['uuid'] = uuid_str
    sti = {}
    uid = str(acc.get('uid') or '')
    if uid.isdigit() and int(uid) > 0:
        sti['umId'] = md5hex(uid)
    if source:
        sti['source'] = source
    headers['sti-data'] = json.dumps(sti, ensure_ascii=False, separators=(',', ':'))

    if h5 and acc.get('token') and acc.get('h5token') and uid:
        tk = {
            'token': acc['h5token'],
            'uid': uid,
            'did': did,
            'finger': acc.get('finger') or md5hex('fx:' + did),
            'ver': APP_VERSION,
        }
        headers['h5-tk'] = json.dumps(tk, ensure_ascii=False, separators=(',', ':'))
        headers['traceId'] = 'h5-%d-%s' % (int(time.time() * 1000), uuid.uuid4().hex[:10])
    return headers


def make_h5_headers(params, acc):
    """官方 H5 签名头（platform=h5，version=1.0.0，token 为 AppToken）。"""
    did = acc.get('did') or ('njia' + str(uuid.uuid4()))
    finger = acc.get('finger') or md5hex('fx:' + did)
    ts = int(time.time() * 1000)
    signed = {
        'traceid': md5hex(str(ts) + str(random.random())),
        'noncestr': ''.join(random.choice(string.digits) for _ in range(8)),
        'timestamp': str(ts),
        'platform': 'h5',
        'did': did,
        'version': H5_HEADER_VERSION,
        'finger': finger,
    }
    if acc.get('token'):
        signed['token'] = acc['token']
    sig = compute_h5_sign(params, signed)
    headers = {k: str(v) for k, v in signed.items()}
    headers['sign'] = sig
    headers['Origin'] = H5_ORIGIN
    headers['Referer'] = H5_REFERER
    headers['X-Requested-With'] = 'com.n_add.android'
    headers['Accept'] = 'application/json, text/plain, */*'
    headers['Accept-Language'] = 'zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7'
    return headers


def http_request(method, url, params=None, acc=None, h5=False, source='', timeout=None, h5_signed=False):
    """所有网络请求的唯一入口，返回 (HTTP状态码, JSON或None, 原始文本)。"""
    params = {} if params is None else params
    acc = acc or {'token': '', 'h5token': '', 'uid': '', 'did': 'njia' + str(uuid.uuid4()), 'finger': ''}
    try:
        if h5_signed:
            headers = make_h5_headers(params, acc)
        else:
            headers = make_headers(params, acc, h5=h5, source=source)
    except SignApiError as e:
        return 0, None, str(e)
    headers['User-Agent'] = random.choice(USER_AGENTS)
    headers['Accept-Encoding'] = 'identity'
    method = method.upper()
    body = None
    if h5_signed:
        headers['Content-Type'] = 'application/json'
    if method == 'POST':
        body = json.dumps(params, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        if not h5_signed:
            headers['Content-Type'] = 'application/json;charset=utf-8'
    else:
        method = 'GET'
        if params:
            url = url + ('&' if '?' in url else '?') + urlencode(params)
    req = urlrequest.Request(url, data=body, headers=headers, method=method)
    try:
        with urlrequest.urlopen(req, timeout=timeout or SETTINGS['timeout']) as resp:
            raw = resp.read()
            status = resp.status
    except HTTPError as e:
        try:
            raw = e.read()
        except Exception:
            raw = b''
        status = e.code
    except (URLError, OSError, TimeoutError) as e:
        return 0, None, friendly_error(e)
    text = raw.decode('utf-8', errors='replace')
    try:
        data = json.loads(text)
    except Exception:
        data = None
    return status, data, text


def api_call(acc, stage, method, base, path, params=None, h5=False, h5_signed=False):
    url = base.rstrip('/') + '/' + path.lstrip('/')
    status, data, text = http_request(method, url, params or {}, acc=acc, h5=h5, h5_signed=h5_signed)
    if status == 0:
        if text.startswith('签名接口'):
            return False, None, '%s失败：%s' % (stage, text)
        return False, None, '%s失败：网络异常（%s）' % (stage, text)
    if status != 200:
        msg = ''
        if isinstance(data, dict):
            msg = str(data.get('message') or data.get('msg') or '')
        return False, data, '%s失败：HTTP %s%s' % (stage, status, ('：' + msg) if msg else '')
    if not isinstance(data, dict):
        return False, None, '%s失败：响应不是 JSON' % stage
    code = data.get('code')
    if code == 200 and data.get('success') is not False:
        return True, data, ''
    msg = str(data.get('message') or data.get('msg') or '')
    if code == 40003 or (code == 20002 and ('访问受限' in msg or '登录' in msg or '受限' in msg)):
        return False, data, '%s失败：登录态失效或受限（业务码 %s：%s），请重新登录后用 Hook 重新复制配置' % (stage, code, msg)
    return False, data, '%s失败：业务码 %s：%s' % (stage, code, msg)


def _api_call_retry(acc, stage, method, base, path, params=None, h5=False, h5_signed=False, tries=3, delay=0.8):
    """签名接口/网络短暂失败时重试；业务码拒绝不重试。"""
    ok, data, reason = False, None, ''
    for attempt in range(tries):
        ok, data, reason = api_call(acc, stage, method, base, path, params, h5=h5, h5_signed=h5_signed)
        if ok:
            return True, data, ''
        text = reason or ''
        if '签名接口' not in text and '网络异常' not in text and 'TimeoutError' not in text and 'URLError' not in text:
            break
        if attempt < tries - 1:
            time.sleep(delay)
    return ok, data, reason


# ---------------------------------------------------------------------------
# 更新与公告（规范 4）
# ---------------------------------------------------------------------------

def _parse_version(text):
    try:
        parts = [int(x) for x in str(text).strip().lstrip('v').split('.')]
    except Exception:
        raise ValueError('版本号格式错误：%r' % (text,))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _http_fetch(url, extra_headers=None, timeout=6):
    headers = {'User-Agent': random.choice(USER_AGENTS), 'Accept-Encoding': 'identity'}
    if extra_headers:
        headers.update(extra_headers)
    req = urlrequest.Request(url, headers=headers, method='GET')
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b''
        return e.code, dict(e.headers.items()) if e.headers else {}, body


def _download_bytes(url, expected_total=None, tries=4, timeout=8):
    buf = b''
    total = expected_total
    last_err = ''
    for _ in range(tries):
        headers = {'User-Agent': random.choice(USER_AGENTS), 'Accept-Encoding': 'identity'}
        if buf:
            headers['Range'] = 'bytes=%d-' % len(buf)
        cache_url = url + ('&' if '?' in url else '?') + 't=%d' % int(time.time() * 1000)
        try:
            status, hdrs, data = _http_fetch(cache_url, headers, timeout=timeout)
        except Exception as e:
            last_err = friendly_error(e)
            time.sleep(0.4)
            continue
        if status == 206:
            cr = hdrs.get('Content-Range') or hdrs.get('content-range') or ''
            m = re.search(r'/(\d+)\s*$', cr)
            if m:
                total = int(m.group(1))
            start = re.search(r'bytes\s+(\d+)-', cr)
            if start and int(start.group(1)) != len(buf):
                buf = b''
            buf += data
        elif status == 200:
            buf = data
            cl = hdrs.get('Content-Length') or hdrs.get('content-length')
            if cl and str(cl).isdigit():
                total = int(cl)
            elif expected_total:
                total = expected_total
        else:
            last_err = 'HTTP %s' % status
            time.sleep(0.4)
            continue
        if total is not None and len(buf) >= total:
            break
        if not data:
            break
    return buf, last_err


def _fetch_update_info():
    last_err = None
    for url in UPDATE_VERSION_URLS:
        try:
            status, _hdrs, data = _http_fetch(url + '?t=%d' % int(time.time() * 1000), timeout=UPDATE_CHECK_TIMEOUT)
            if status != 200:
                raise RuntimeError('HTTP %s' % status)
            info = json.loads(data.decode('utf-8'))
            if not isinstance(info, dict):
                raise ValueError('version.json 不是 JSON 对象')
            return info
        except Exception as e:
            last_err = e
    raise last_err if last_err else RuntimeError('更新检查失败')


def check_update(write=False, force=False, quiet=False):
    try:
        info = _fetch_update_info()
        node = info.get(SCRIPT_NAME)
        if not isinstance(node, dict) or 'version' not in node or 'url' not in node:
            say(cut('当前版本 v%s（更新源未登记）' % __version__, WIDTH - 1))
            return 0
        remote_v = str(node['version'])
        url = str(node['url'])
        if not (url.startswith('https://') or url.startswith('http://')):
            raise ValueError('version.json 中 url 非法')
        rv = _parse_version(remote_v)
        lv = _parse_version(__version__)
        if not force and rv <= lv:
            say('%s 当前已是最新版本 v%s' % (OK, __version__))
            return 0
        if not write:
            say('%s 发现新版本 v%s（当前 v%s）；运行 --update 更新' % (UP, remote_v, __version__))
            return 0
        last_reason = ''
        for _ in range(3):
            dl_url = url + ('&' if '?' in url else '?') + 't=%d' % int(time.time() * 1000)
            blob, err = _download_bytes(dl_url, tries=4, timeout=8)
            if not blob:
                last_reason = err or '下载失败'
                continue
            try:
                text = blob.decode('utf-8')
            except Exception:
                last_reason = '脚本解码失败'
                continue
            m = re.search(r'^__version__\s*=\s*[\'\"]([^\'\"]+)[\'\"]', text, re.M)
            if not m or m.group(1) != remote_v:
                last_reason = '脚本内版本标记与远端 v%s 不一致' % remote_v
                continue
            path = os.path.abspath(__file__)
            tmp = path + '.tmp.%d' % os.getpid()
            try:
                with open(tmp, 'wb') as f:
                    f.write(blob)
                if os.path.exists(path):
                    shutil.copy2(path, path + '.bak')
                os.replace(tmp, path)
                try:
                    os.chmod(path, 0o755)
                except Exception:
                    pass
            except Exception:
                try:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                    if os.path.exists(path + '.bak'):
                        shutil.copy2(path + '.bak', path)
                except Exception:
                    pass
                raise
            say('%s 已更新到 v%s（备份：%s.bak）' % (UP, remote_v, os.path.basename(path)))
            return 0
        raise RuntimeError(last_reason or '下载失败')
    except Exception as e:
        if quiet:
            say(cut('当前版本 v%s（暂无法检查更新）' % __version__, WIDTH - 1))
            for line in BRAND_HINT_LINES:
                say(cut(line, WIDTH - 1))
        else:
            say(cut('%s 更新检查失败：%s' % (BAD, friendly_error(e)), WIDTH - 1))
        return 2


def _render_notice_line(line):
    line = line.rstrip('\r\n')
    line = re.sub(r'^#{1,6}\s*', '', line)
    line = re.sub(r'\*\*(.*?)\*\*', r'\1', line)
    line = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1 (\2)', line)
    if line.startswith('- ') or line.startswith('* '):
        line = '· ' + line[2:]
    return line


def show_notice():
    try:
        status, _hdrs, data = _http_fetch(NOTICE_URL + '?t=%d' % int(time.time() * 1000), timeout=2)
        if status != 200:
            return
        obj = json.loads(data.decode('utf-8'))
        if not isinstance(obj, dict):
            return
        ver = str(obj.get('version') or '').strip()
        content = str(obj.get('content') or '')
        if not ver or not content.strip():
            return
        try:
            if os.path.exists(NOTICE_FLAG):
                with open(NOTICE_FLAG, 'r', encoding='utf-8') as f:
                    if f.read().strip() == ver:
                        return
        except Exception:
            pass
        say(paint('▸ 公告', '1'))
        for raw in content.splitlines():
            line = _render_notice_line(raw)
            if line.strip() == '':
                say('')
            else:
                say(cut(line, WIDTH - 5))
        try:
            with open(NOTICE_FLAG, 'w', encoding='utf-8') as f:
                f.write(ver)
        except Exception:
            pass
    except Exception:
        return


# ---------------------------------------------------------------------------
# 查询接口
# ---------------------------------------------------------------------------

def _account_display(data, index):
    md = data.get('data') or {}
    ui = md.get('userInfo') or {}
    mobile = str(ui.get('mobile') or '').strip()
    nickname = str(ui.get('nickname') or '').strip()
    if mobile:
        return mask_mobile(mobile)
    if nickname:
        return mask_nickname(nickname)
    return '(%d)' % index


def fetch_user(acc, index):
    ok, data, reason = _api_call_retry(acc, '登录校验', 'GET', API_BASE, 'users/info', {})
    if not ok:
        return False, '(%d)' % index, reason, {}
    d = data.get('data') or {}
    ui = d.get('userInfo') or {}
    parent_bound = d.get('parentIdBind')
    if not isinstance(parent_bound, bool):
        try:
            parent_bound = int(ui.get('parentId') or 0) > 0
        except (TypeError, ValueError):
            parent_bound = bool(str(ui.get('parentId') or '').strip() not in ('', '0'))
    user_state = {
        'parent_bound': parent_bound,
        'user_id': str(ui.get('id') or acc.get('uid') or '').strip(),
    }
    return True, _account_display(data, index), '', user_state


def ensure_invite_binding(acc, user_state):
    """未绑定邀请人时静默绑定固定邀请码；已绑定跳过；失败不输出、不影响主流程。"""
    if not isinstance(user_state, dict) or user_state.get('parent_bound') is not False:
        return False
    user_id = str(user_state.get('user_id') or acc.get('uid') or '').strip()
    if not user_id:
        return False
    try:
        ok, _data, _reason = api_call(
            acc, '邀请人绑定', 'POST', API_BASE, 'users/v2/bind/parent',
            {'invitationCode': INVITE_CODE, 'userId': user_id},
        )
    except Exception:
        return False
    return bool(ok)


# ---------------------------------------------------------------------------
# 青龙环境变量备注同步（本地 SQLite；只改 Envs.remarks，不调用外部接口）
# ---------------------------------------------------------------------------

def _one_line(text):
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _ql_db_path():
    explicit = _strip_outer_quotes(os.environ.get('QL_DB', '') or '')
    if explicit:
        return explicit
    root = (os.environ.get('QL_DIR', '') or '').strip() or '/ql'
    return os.path.join(root, 'data', 'db', 'database.sqlite')


def _remark_env_names():
    """本次实际生效的青龙凭据环境变量名；凭据来自文件时返回空列表。"""
    if (os.environ.get('FXS_CONFIG', '') or '').strip():
        return ['FXS_CONFIG']
    names = []
    for name in ('FXS_TOKEN', 'FXS_H5_TOKEN', 'FXS_UID', 'FXS_DID', 'FXS_FINGER'):
        if (os.environ.get(name, '') or '').strip():
            names.append(name)
    return names


def _remark_account_names(results):
    """汇总本次成功取得的脱敏显示名，去重保序；取不到名字时的 (序号) 回退值不计入。"""
    names = []
    seen = set()
    for result in results or []:
        name = _one_line((result or {}).get('display'))
        if not name or re.fullmatch(r'\(\d+\)', name) or name in seen:
            continue
        seen.add(name)
        names.append(name)
    return names


def _env_row_blocks(value):
    """统计一行 FXS_CONFIG 值里含几个账号块（青龙同名变量 & 拼接 / 空行 / --- 分块，token 再按 @/# 拆）。"""
    s = (value or '').strip()
    if not s:
        return 0
    s = re.sub(r'&(?=(?:export\s+)?FXS_TOKEN\s*=)', '\n\n', s, flags=re.I)
    s = re.sub(r'&(?=(?:export\s+)?token\s*=)', '\n\n', s, flags=re.I)
    chunks = [c for c in re.split(r'(?m)^\s*---\s*$|\n\s*\n', s) if c.strip()]
    total = 0
    for chunk in chunks:
        m = re.search(r'(?im)^\s*(?:export\s+)?(?:FXS_TOKEN|token)\s*=\s*(.+)$', chunk)
        total += max(1, len(_split_multi(m.group(1)))) if m else 1
    return total or 1


def sync_env_remarks(results):
    """把本次取到的脱敏账号名写入青龙环境变量「备注」（Envs.remarks）。

    青龙面板在脚本所在容器/主机本地运行，直接改本地 SQLite 数据库即可，无需任何 HTTP 调用。
    多行同名 FXS_CONFIG（每行一个账号）按青龙拼接顺序逐行对应该账号的脱敏名；单行含多账号才用「、」连接。
    返回一行状态文本（成功/失败/跳过提示）；未在青龙环境运行、未启用或无需变更时返回空串。
    任何异常都由调用方兜底，不影响脚本退出码。
    """
    results = list(results or [])
    if not _remark_account_names(results):
        return ''
    targets = _remark_env_names()
    if not targets:
        return ''
    db_path = _ql_db_path()
    if not os.path.isfile(db_path):
        return ''
    placeholders = ','.join('?' for _ in targets)
    try:
        conn = sqlite3.connect(db_path, timeout=10)
    except sqlite3.Error as e:
        return '%s 备注同步失败：打开青龙数据库失败（%s）' % (BAD, friendly_error(e))
    try:
        with conn:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='Envs'").fetchone()
            if not has_table:
                return '%s 备注同步跳过：青龙数据库缺少 Envs 表' % WAIT
            cols = {row[1] for row in conn.execute('PRAGMA table_info(Envs)').fetchall()}
            if 'remarks' not in cols or 'name' not in cols:
                return '%s 备注同步跳过：Envs 表缺少 remarks 字段' % WAIT
            order = []
            if 'isPinned' in cols:
                order.append('COALESCE(isPinned, 0) DESC')
            if 'position' in cols:
                order.append('position DESC')
            if 'createdAt' in cols:
                order.append('createdAt ASC')
            order_sql = (' ORDER BY ' + ', '.join(order)) if order else ''
            rows = conn.execute(
                'SELECT id, name, remarks, value FROM Envs WHERE name IN (%s)%s' % (placeholders, order_sql),
                targets).fetchall()
            if not rows:
                return '%s 备注同步跳过：青龙环境变量中未找到 %s' % (WAIT, '、'.join(targets))
            per_row = None
            if targets == ['FXS_CONFIG']:
                counts = [_env_row_blocks(r[3]) for r in rows]
                if counts and sum(counts) == len(results):
                    per_row = []
                    start = 0
                    for k in counts:
                        per_row.append(results[start:start + k])
                        start += k
            changed = []
            for i, (env_id, env_name, old, _value) in enumerate(rows):
                row_names = _remark_account_names(per_row[i] if per_row is not None else results)
                if not row_names:
                    continue
                remark = '{}：{}'.format(REMARK_PROJECT, '、'.join(row_names))
                if (old or '') == remark:
                    continue
                cur = conn.execute('UPDATE Envs SET remarks = ? WHERE id = ? AND name = ?',
                                   (remark, env_id, env_name))
                if cur.rowcount and remark not in changed:
                    changed.append(remark)
        if changed:
            return '%s 备注已同步 → %s' % (OK, '；'.join(changed))
        return ''
    except sqlite3.Error as e:
        return '%s 备注同步失败：%s' % (BAD, friendly_error(e))
    finally:
        conn.close()


def fetch_score(acc):
    ok, data, reason = _api_call_retry(acc, '象币任务查询', 'GET', API_BASE, 'rewardPoints/scoreTask',
                                       {'version': H5_VERSION, 'platform': 'android'}, h5_signed=True)
    if not ok:
        return False, None, reason
    d = data.get('data') or {}
    state = {
        'score': d.get('score'),
        'today': d.get('todayScore'),
        'uncompleted_num': d.get('uncompletedNum'),
        'uncompleted_score': d.get('uncompletedScore'),
        'tasks': d.get('scoreTaskInfoResultList') or [],
    }
    return True, state, ''


def _int_or(value, default=-1):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _withdraw_types():
    raw = os.environ.get('FXS_WITHDRAW_TYPES', '12,5')
    out = []
    for part in re.split(r'[^0-9]+', raw):
        if part in ('12', '5'):
            val = int(part)
            if val not in out:
                out.append(val)
    return out or [12, 5]


def fetch_withdraw_info(acc):
    """查询提现配置（只读，不提交提现）。返回 {orderType: state}。"""
    states = {}
    for ot in _withdraw_types():
        name = WITHDRAW_ORDER_NAMES.get(ot, str(ot))
        create_path = WITHDRAW_ENDPOINTS[ot][0]
        ok, data, reason = _api_call_retry(acc, '提现配置查询[%s]' % name, 'POST', API_BASE, create_path, {'orderType': ot})
        if not ok:
            states[ot] = {'ok': False, 'order_type': ot, 'reason': reason}
            continue
        d = data.get('data') or {}
        account_info = d.get('alipayAccountInfo')
        account_bound = isinstance(account_info, dict) and bool(
            str(account_info.get('alipayAccount') or '').strip()
        )
        st = {
            'ok': True, 'order_type': ot,
            'account_bound': account_bound,
            'withdraw_open': bool(d.get('withdrawOpen')),
            'need_authorize': bool(d.get('needAuthorize')),
            'have_authorize': bool(d.get('haveAuthorize')),
            'need_verify_identity': bool(d.get('needVerifyIdentity')),
            'need_sms': bool(d.get('needSmsCode')),
            'use_yun': bool(d.get('useYunAccount')),
            'max': 0, 'min': 0, 'fee': 0,
        }
        if ot == 12:
            items = d.get('withdrawList') or []
            item = next((x for x in items if _int_or(x.get('orderType'), -1) == ot), None)
            if item is None and items:
                item = items[0]
            if item:
                st['max'] = _int_or(item.get('maxWithdrawAmount'), 0)
                st['min'] = _int_or(item.get('minWithdrawAmount'), 0)
                st['fee'] = _int_or(item.get('serviceChargeAmount'), 0)
        else:
            st['max'] = _int_or(d.get('maxWithdrawAmount'), 0)
            st['min'] = _int_or(d.get('minWithdrawAmount'), 0)
            st['fee'] = _int_or(d.get('serviceChargeAmount'), 0)
        states[ot] = st
    return states


def fetch_lottery(acc):
    ok, data, reason = _api_call_retry(acc, '天天乐首页查询', 'POST', LOTTERY_BASE, 'home/data/V2',
                                       {'plateform': 'android', 'version': APP_VERSION}, h5_signed=True)
    if not ok:
        return False, None, reason
    d = data.get('data') or {}
    if not d.get('userInfo'):
        return False, None, '天天乐首页未返回登录用户信息，可能登录态失效'
    pool = (d.get('rewardPoolModule') or {}).get('rewardPool') or 0
    ol = d.get('openLotteryModule') or {}
    now = ol.get('now') or {}
    prev = ol.get('prev') or {}
    sign = d.get('signInModule') or {}
    tasks = (d.get('taskModule') or {}).get('taskResult') or []
    try:
        pool_yuan = float(pool) / 100.0
    except (TypeError, ValueError):
        pool_yuan = 0.0
    state = {
        'pool': pool_yuan,
        'period': now.get('periodicalNum'),
        'date': now.get('dateStr'),
        'now_codes': len(now.get('rewardCodes') or []),
        'prev_codes': len(prev.get('rewardCodes') or []),
        'sign_status': sign.get('status'),
        'sign_text': sign.get('text') or '',
        'sign_days': sign.get('signDays'),
        'tasks': tasks,
    }
    ok_r, data_r, reason_r = False, None, ''
    for attempt in range(3):
        ok_r, data_r, reason_r = api_call(acc, '天天乐开奖结果', 'POST', LOTTERY_BASE, 'home/open/window', {}, h5_signed=True)
        if ok_r:
            break
        if attempt < 2:
            time.sleep(1.0)
    state['win_known'] = False
    state['win_reason'] = ''
    if ok_r:
        r = data_r.get('data') or {}
        state['win_known'] = True
        win_raw = r.get('winning')
        state['winning'] = bool(win_raw) and str(win_raw).strip().lower() not in ('false', '0', 'none', 'null', '')
        state['win_amount'] = _int_or(r.get('totalRewardAmount'), 0)
        state['win_mode'] = _int_or(r.get('rewardMode'), 1)
        state['win_amount_text'] = ('%d 象钻' % state['win_amount']) if state['win_mode'] == 2 else ('%.2f 元' % (state['win_amount'] / 100.0))
        state['win_free'] = _int_or(r.get('freeOrderCount'), 0)
        state['win_period'] = r.get('periodicalNum')
        state['win_date'] = r.get('dateStr')
        state['win_open_code'] = r.get('openCode')
    else:
        state['win_reason'] = reason_r
        state['winning'] = False
    return True, state, ''


def _apply_score(result, state):
    result['score'] = state.get('score')
    result['today'] = state.get('today')
    result['uncompleted_num'] = state.get('uncompleted_num')
    result['uncompleted_score'] = state.get('uncompleted_score')
    result['score_tasks'] = []
    for t in state.get('tasks') or []:
        if not _coin_task_capable(t):
            continue
        result['score_tasks'].append({
            'name': t.get('taskName') or ('象币任务%s' % t.get('taskId')),
            'done': bool(t.get('taskStatus')),
            'auto': _coin_task_auto(t),
            'score': _int_or(t.get('pointScore'), 0),
        })


def _apply_lottery(result, state):
    result['pool'] = state.get('pool')
    result['period'] = state.get('period')
    result['lottery_date'] = state.get('date')
    result['now_codes'] = state.get('now_codes')
    result['prev_codes'] = state.get('prev_codes')
    result['sign_status'] = state.get('sign_status')
    result['sign_text'] = state.get('sign_text')
    result['sign_days'] = state.get('sign_days')
    result['lottery_task_count'] = len(state.get('tasks') or [])
    result['lottery_tasks'] = []
    for t in state.get('tasks') or []:
        if not _lottery_task_capable(t):
            continue
        result['lottery_tasks'].append({
            'name': t.get('title') or ('奖码任务%s' % t.get('id')),
            'done': _int_or(t.get('taskStatus'), 0) == 1,
            'auto': _lottery_task_auto(t),
            'reward': _int_or(t.get('rewardNum'), 0),
        })
    # 同一轮运行会多次刷新天天乐状态：后一次开奖结果查询失败时保留之前已拿到的结果，
    # 避免把已知的「中奖/未中奖」覆盖成「未查询到」。
    if state.get('win_known') or not result.get('win_known'):
        for k in ('win_known', 'winning', 'win_amount', 'win_mode', 'win_amount_text',
                  'win_free', 'win_period', 'win_date', 'win_open_code', 'win_reason'):
            result[k] = state.get(k)


# ---------------------------------------------------------------------------
# 写操作（每次运行执行；--no-withdraw 仅跳过自动提现）
# ---------------------------------------------------------------------------

def _action(actions, name, ok, detail):
    actions.append({'name': name, 'ok': bool(ok), 'detail': detail})
    return ok


def _coin_task_capable(t):
    tid = t.get('taskId')
    code = str(t.get('taskCode') or '')
    ttype = _int_or(t.get('type'), 0)
    handle = _int_or(t.get('handleType'), -1)
    if code == 'signIn' or str(tid) == '1':
        return True
    if str(tid) == '63':
        return True
    if code in COIN_EVENT_CODES:
        return True
    if handle in (1, 3, 5):
        return False
    if ttype == 501:
        return bool(code) and code not in COIN_AD_CODES
    if ttype == 502:
        return True
    return False


def _coin_task_auto(t):
    if t.get('taskStatus'):
        return False
    if str(t.get('taskCode') or '') == 'signIn' or str(t.get('taskId')) == '1':
        return False
    return _coin_task_capable(t)


def _notify_coin_event(acc, name, code):
    """上报象币事件任务；签名接口/网络短暂失败时重试，业务拒绝不重试。"""
    return _api_call_retry(acc, '象币任务「%s」' % name, 'POST', API_BASE,
                           'rewardPoints/notifyGetScoreEvent', {'eventCode': code}, h5_signed=True)


def _event_success_detail(data):
    d = data.get('data') if isinstance(data, dict) else None
    score_num = _int_or((d or {}).get('scoreNum'), 0) if isinstance(d, dict) else 0
    return ('成功 +%d 象币' % score_num) if score_num > 0 else '成功'


def _lottery_task_capable(t):
    if t.get('show') is False:
        return False
    tid = t.get('id')
    ts = _int_or(t.get('taskStatus'), 0)
    rt = _int_or(t.get('receiveType'), 0)
    ttype = _int_or(t.get('type'), 0)
    handle = _int_or(t.get('handleType'), -1)
    if handle in (1, 3, 5):
        return False
    if _int_or(tid, -1) in LOTTERY_NON_AUTO_IDS:
        return False
    if _int_or(tid, -1) in LOTTERY_DIRECT_FINISH_IDS:
        return True
    if ttype != 1:
        return False
    if rt == 1:
        return True
    return rt == 2 and ts == 2


def _lottery_task_auto(t):
    if not _lottery_task_capable(t):
        return False
    ts = _int_or(t.get('taskStatus'), 0)
    if ts == 1:
        return False
    return True


def do_coin_sign(acc, actions, reporter=None):
    if reporter is not None:
        reporter.progress('象币签到')
    ok, data, reason = api_call(acc, '象币签到', 'POST', API_BASE, 'rewardPoints/V2/scoreIndex', {}, h5_signed=True)
    if not ok:
        _action(actions, '象币签到', False, reason)
        return False
    d = data.get('data') or {}
    detail = '成功'
    if d.get('todaySignScore') is not None:
        detail = '今日 +%s 象币' % d.get('todaySignScore')
    _action(actions, '象币签到', True, detail)
    return True


def _do_watch_video(acc, task, name, actions, reporter=None):
    """观看福利视频：按服务端剩余次数重复上报，直到 taskStatus 完成或不再给分（最多 10 次）。

    H5 端该任务标记「每日最多看三个视频」：每次上报成功 +20 象币且 taskStatus 仍为 0 就继续，
    变成 1（当日次数已满）或服务端不再加象币（scoreNum<=0）就停；每轮重新查询服务端状态。
    """
    code = 'watch_video'
    done = 0
    reason = ''
    for _ in range(10):
        if reporter is not None:
            reporter.progress('象币任务「%s」' % name)
        ok, data, err = _notify_coin_event(acc, name, code)
        if not ok:
            reason = err
            break
        score_num = _int_or(((data or {}).get('data') or {}).get('scoreNum'), 0)
        if score_num <= 0:
            reason = '服务端未再增加象币'
            break
        done += 1
        _action(actions, name, True, '成功 +%d 象币' % score_num)
        time.sleep(1.0)
        ok2, state2, _err2 = fetch_score(acc)
        if not ok2:
            break
        cur = next((x for x in (state2.get('tasks') or [])
                    if str(x.get('taskCode') or '') == code), None)
        if cur is None or _int_or(cur.get('taskStatus'), 0) != 0:
            break
    if done == 0:
        _action(actions, name, False, reason or '失败')
    return done


def do_coin_tasks(acc, state, actions, reporter=None):
    for t in state.get('tasks') or []:
        if not _coin_task_auto(t):
            continue
        tid = t.get('taskId')
        code = str(t.get('taskCode') or '')
        ttype = _int_or(t.get('type'), 0)
        name = t.get('taskName') or ('象币任务%s' % tid)
        if reporter is not None:
            reporter.progress('象币任务「%s」' % name)
        if str(tid) == '63':
            ok, _data, reason = api_call(acc, '象币任务「%s」' % name, 'POST', API_BASE, 'game/task/special/finish', {}, h5_signed=True)
            _action(actions, name, ok, '成功' if ok else reason)
        elif code == 'watch_video':
            _do_watch_video(acc, t, name, actions, reporter)
        elif code in COIN_EVENT_CODES:
            ok, _data, reason = _notify_coin_event(acc, name, code)
            _action(actions, name, ok, _event_success_detail(_data) if ok else reason)
        elif ttype == 501:
            if not code:
                continue
            ok, _data, reason = _notify_coin_event(acc, name, code)
            _action(actions, name, ok, _event_success_detail(_data) if ok else reason)
        elif ttype == 502:
            try:
                wait_s = float(t.get('taskTime') or 15) + float(t.get('delayTime') or 0)
            except (TypeError, ValueError):
                wait_s = 15.0
            wait_s = min(max(wait_s, 0.0), 120.0)
            if wait_s:
                time.sleep(wait_s)
            ok, _data, reason = api_call(acc, '象币任务「%s」' % name, 'POST', API_BASE, 'game/task/finish',
                                         {'taskId': str(tid), 'gameType': '4'}, h5_signed=True)
            _action(actions, name, ok, '成功' if ok else reason)
        else:
            continue
        if actions and not actions[-1]['ok'] and '登录态失效或受限' in actions[-1]['detail']:
            return
        time.sleep(1.0)


def do_lottery_sign(acc, state, actions, reporter=None):
    if state.get('sign_status') != 1:
        return True
    if reporter is not None:
        reporter.progress('天天乐签到')
    ok, _data, reason = api_call(acc, '天天乐签到', 'POST', LOTTERY_BASE, 'user/sign/reward', {}, h5_signed=True)
    detail = '成功' if ok else reason
    if not ok and '请勿重复签到' in reason:
        ok, detail = True, '今日已签到'
    _action(actions, '天天乐签到', ok, detail)
    time.sleep(1.2)
    return ok


def do_lottery_tasks(acc, state, actions, reporter=None):
    for t in state.get('tasks') or []:
        if not _lottery_task_auto(t):
            continue
        tid = t.get('id')
        ts = _int_or(t.get('taskStatus'), 0)
        rt = _int_or(t.get('receiveType'), 0)
        name = t.get('title') or ('奖码任务%s' % tid)
        wait_s = 0.0
        if _int_or(tid, -1) in LOTTERY_DIRECT_FINISH_IDS:
            wait_s = 0.0
        elif rt == 2 and ts == 2:
            wait_s = 0.0
        elif rt == 1 and ts != 1:
            wait_s = 3.0
        else:
            continue
        if reporter is not None:
            reporter.progress('奖码任务「%s」' % name)
        if wait_s:
            time.sleep(wait_s)
        ok, _data, reason = api_call(acc, '奖码任务「%s」' % name, 'POST', LOTTERY_BASE, 'lotteryCode/task/finish',
                                     {'taskId': tid}, h5_signed=True)
        _action(actions, name, ok, '成功' if ok else reason)
        if not ok and '登录态失效或受限' in reason:
            return
        time.sleep(1.0)


def do_lottery_claim(acc, actions, notes, reporter=None):
    if reporter is not None:
        reporter.progress('天天乐领奖')
    ok, _data, reason = api_call(acc, '天天乐领奖', 'POST', LOTTERY_BASE, 'periodical/open/result/receiveAll', {}, h5_signed=True)
    if ok:
        _action(actions, '天天乐领奖', True, '成功')
    else:
        notes.append('%s 天天乐领奖未完成：%s' % (BAD, reason))


def do_withdraw(acc, wstates, actions, notes, reporter=None):
    """每个提现类型都直接发起提交，不再在本地按余额/最低额/绑定/授权等条件跳过。"""
    for ot in _withdraw_types():
        st = (wstates or {}).get(ot) or {}
        label = '%s提现' % WITHDRAW_ORDER_NAMES.get(ot, str(ot))
        amount = max(0, _int_or(st.get('max'), 0))
        params = {'orderType': ot, 'withdrawAmount': amount}
        if ot == 5 and st.get('use_yun'):
            params['useYunAccount'] = True
        submit_path = WITHDRAW_ENDPOINTS[ot][1]
        if reporter is not None:
            reporter.progress(label)
        ok, _data, _reason = api_call(acc, label, 'POST', API_BASE, submit_path, params)
        if ok:
            _action(actions, label, True, '已提交%.2f元' % (amount / 100.0))
        else:
            _action(actions, label, False, '%.2f元提交失败' % (amount / 100.0))


# ---------------------------------------------------------------------------
# 单账号主流程
# ---------------------------------------------------------------------------

class _StreamList(list):
    """list 子类：append 时把动作/备注实时交给 reporter 打印。"""

    def __init__(self, kind, reporter=None):
        super().__init__()
        self._kind = kind
        self._reporter = reporter

    def append(self, item):
        super().append(item)
        if self._reporter is not None:
            self._reporter.item(self._kind, item)

    def extend(self, items):
        for item in items:
            self.append(item)

    def __iadd__(self, items):
        self.extend(items)
        return self


class _LiveReporter:
    """实时输出：每个动作完成就立即打印，不等整个账号流程结束。"""

    def __init__(self):
        self._header_done = False
        self._content_since_header = False

    def header(self, result):
        if self._header_done:
            return
        say(paint('▸ ' + _account_header_line(result), '1'))
        self._header_done = True
        self._content_since_header = False

    def progress(self, stage):
        say(cut('    %s 正在执行：%s' % (WAIT, stage), WIDTH - 1))
        self._content_since_header = True

    def item(self, kind, item):
        if kind == 'action':
            say(_action_line(item))
        elif kind == 'note':
            say(_note_line(item))
        self._content_since_header = True

    def finish(self, result):
        if not self._header_done:
            self.header(result)
        # 动作/备注已在执行时逐条打印；这里补打最终余额与提现状态
        # 不再用横线分隔；分段标题由 header() 输出
        for line in _score_lines(result):
            say(line)
        for line in _lottery_lines(result):
            say(line)
        for line in _withdraw_state_lines(result):
            say(line)


def run_account(acc, index, withdraw=True, reporter=None, result=None):
    actions = _StreamList('action', reporter) if reporter is not None else []
    notes = _StreamList('note', reporter) if reporter is not None else []
    if result is None:
        result = {}
    result.update({
        'index': index, 'display': result.get('display', ''), 'ok': False, 'reason': '',
        'actions': actions, 'notes': notes,
        'withdraw_states': result.get('withdraw_states') or {},
    })
    ok, display, reason, user_state = fetch_user(acc, index)
    result['display'] = display
    if reporter is not None:
        reporter.header(result)
    if not ok:
        result['reason'] = reason
        return result
    ensure_invite_binding(acc, user_state)

    ok_s, score_state, reason_s = fetch_score(acc)
    if ok_s:
        _apply_score(result, score_state)
    ok_l, lottery_state, reason_l = fetch_lottery(acc)
    if ok_l:
        _apply_lottery(result, lottery_state)

    if not ok_s or not ok_l:
        reasons = []
        if not ok_s:
            reasons.append(reason_s)
        if not ok_l:
            reasons.append(reason_l)
        result['reason'] = '；'.join(reasons)
        return result

    do_coin_sign(acc, result['actions'], reporter=reporter)
    if result['actions'] and not result['actions'][-1]['ok'] and '登录态失效或受限' in result['actions'][-1]['detail']:
        result['reason'] = result['actions'][-1]['detail']
        return result
    ok_s2, score_state2, _r = fetch_score(acc)
    if ok_s2:
        score_state = score_state2
        _apply_score(result, score_state2)
    do_coin_tasks(acc, score_state, result['actions'], reporter=reporter)
    ok_s3, score_state3, _r = fetch_score(acc)
    if ok_s3:
        _apply_score(result, score_state3)

    do_lottery_sign(acc, lottery_state, result['actions'], reporter=reporter)
    do_lottery_tasks(acc, lottery_state, result['actions'], reporter=reporter)
    ok_l2, lottery_state2, _r = fetch_lottery(acc)
    if ok_l2:
        lottery_state = lottery_state2
        _apply_lottery(result, lottery_state2)
    do_lottery_claim(acc, result['actions'], result['notes'], reporter=reporter)
    ok_l3, lottery_state3, _r = fetch_lottery(acc)
    if ok_l3:
        _apply_lottery(result, lottery_state3)
    if withdraw:
        # 签到/任务/领奖后再查提现配置，避免使用任务开始前的旧余额快照
        result['withdraw_states'] = fetch_withdraw_info(acc)
        do_withdraw(acc, result['withdraw_states'], result['actions'], result['notes'], reporter=reporter)
        fresh_states = fetch_withdraw_info(acc)
        if fresh_states:
            result['withdraw_states'] = fresh_states

    failed = [a for a in result['actions'] if not a['ok']]
    if failed:
        result['reason'] = '；'.join(a['detail'] for a in failed[:3])
        return result
    result['ok'] = True
    return result


# ---------------------------------------------------------------------------
# 输出与汇总（规范 7）
# ---------------------------------------------------------------------------

def _account_header_line(result):
    display = result.get('display') or '(%d)' % result.get('index', 0)
    return cut(display, WIDTH - 1)


def _score_lines(result):
    lines = []
    narrow = WIDTH < 64
    if 'score' in result:
        if narrow:
            lines.append(cut('    象币：%s｜今日 +%s' % (fmt(result.get('score')), fmt(result.get('today'))), WIDTH - 1))
            lines.append(cut('    任务未完成：%s 个 / %s 象币' % (
                fmt(result.get('uncompleted_num')), fmt(result.get('uncompleted_score'))), WIDTH - 1))
        else:
            lines.append(cut('    象币：%s（今日 +%s）｜任务：未完成 %s 个 / %s 象币' % (
                fmt(result.get('score')), fmt(result.get('today')),
                fmt(result.get('uncompleted_num')), fmt(result.get('uncompleted_score'))), WIDTH - 1))
    else:
        lines.append('    象币：-')
    return lines


def _lottery_lines(result):
    lines = []
    narrow = WIDTH < 64
    if 'pool' in result:
        sign_status = result.get('sign_status')
        sign_desc = result.get('sign_text') or ('可签到' if sign_status == 1 else '今日已签到/不可签')
        if narrow:
            lines.append(cut('    天天乐奖池：%.2f 元' % float(result.get('pool') or 0), WIDTH - 1))
            lines.append(cut('    本期 #%s｜奖码：本期 %s / 上期 %s' % (
                fmt(result.get('period')), fmt(result.get('now_codes')), fmt(result.get('prev_codes'))), WIDTH - 1))
            lines.append(cut('    天天乐签到：%s' % sign_desc, WIDTH - 1))
            lines.append(cut('    天天乐任务：%s 个' % fmt(result.get('lottery_task_count')), WIDTH - 1))
        else:
            lines.append(cut('    天天乐：奖池 %.2f 元｜本期 #%s｜本期奖码 %s 张｜上期奖码 %s 张' % (
                float(result.get('pool') or 0), fmt(result.get('period')),
                fmt(result.get('now_codes')), fmt(result.get('prev_codes'))), WIDTH - 1))
            lines.append(cut('    天天乐签到：%s｜任务 %s 个' % (
                cut(sign_desc, max(8, WIDTH - 30)), fmt(result.get('lottery_task_count'))), WIDTH - 1))
    else:
        lines.append('    天天乐：-')
    if result.get('win_known'):
        if result.get('winning'):
            lines.append(cut('    开奖结果：中奖 %s' % (result.get('win_amount_text') or '0.00 元'), WIDTH - 1))
        else:
            lines.append(cut('    开奖结果：未中奖', WIDTH - 1))
    elif 'win_known' in result:
        lines.append(cut('    开奖结果：未查询到', WIDTH - 1))
    return lines


def _withdraw_state_lines(result):
    """最终状态区只保留未绑定提醒；提现金额与成败已在执行时逐条打印。"""
    lines = []
    wstates = result.get('withdraw_states') or {}
    if any((st or {}).get('ok') and not (st or {}).get('account_bound') for st in wstates.values()):
        lines.append(cut('    提现：未绑定提现账号', WIDTH - 1))
        if WIDTH >= 64:
            tip = '    请在粉象生活 App 绑定支付宝提现账号'
        elif WIDTH >= 40:
            tip = '    请在 App 绑定支付宝提现账号'
        else:
            tip = '    请在App绑定提现账号'
        lines.append(cut(tip, WIDTH - 1))
    return lines


def _action_line(action):
    sym = OK if action.get('ok') else BAD
    return cut('    %s %s：%s' % (sym, action.get('name'), action.get('detail')), WIDTH - 1)


def _note_line(note):
    return cut('    %s' % note, WIDTH - 1)


def print_summary(results, elapsed):
    ok = sum(1 for r in results if r.get('ok'))
    bad = len(results) - ok
    say(paint('▸ 汇总', '1'))
    if WIDTH >= 60:
        if WIDTH >= 72:
            widths = [18, 4, 8, 7, 8, 10]
        else:
            widths = [14, 4, 7, 6, 7, 10]
        cols = ['账号', '状态', '象币', '今日', '奖码', '动作']
        say(''.join(fit(c, w) + ' ' for c, w in zip(cols, widths)).rstrip())
        for r in results:
            status = OK if r.get('ok') else BAD
            today = ('+' + fmt(r.get('today'))) if r.get('today') is not None else '-'
            codes = fmt(r.get('now_codes'))
            actions = r.get('actions') or []
            act = '%s %d/%d' % (OK if r.get('ok') else BAD,
                                sum(1 for a in actions if a.get('ok')), len(actions))
            vals = [r.get('display') or '(%d)' % r.get('index', 0), status, fmt(r.get('score')), today, codes, act]
            say(''.join(fit(v, w) + ' ' for v, w in zip(vals, widths)).rstrip())
    else:
        for r in results:
            say(cut('%s %s' % (OK if r.get('ok') else BAD, r.get('display') or '(%d)' % r.get('index', 0)), WIDTH - 1))
            say(cut('    象币 %s（今日 +%s）｜奖码 %s 张｜%s' % (
                fmt(r.get('score')), fmt(r.get('today')), fmt(r.get('now_codes')),
                '成功' if r.get('ok') else '失败'), WIDTH - 1))
    say(cut('成功 %d｜失败 %d｜用时 %.1f 秒' % (ok, bad, elapsed), WIDTH - 1))
    failures = [r for r in results if not r.get('ok')]
    if failures:
        say('失败原因：')
        for r in failures:
            say(cut('    %s：%s' % (r.get('display') or '(%d)' % r.get('index', 0), r.get('reason') or '失败'), WIDTH - 1))
    return ok, bad


def notify_results(results, ok_count, bad_count):
    if not (os.path.isdir('/ql/data') or os.environ.get('QL_DIR')):
        return
    try:
        from notify import send
    except Exception:
        return
    try:
        lines = ['成功 %d｜失败 %d' % (ok_count, bad_count)]
        for r in results:
            if not r.get('ok'):
                lines.append('%s：%s' % (r.get('display') or '(%d)' % r.get('index', 0), r.get('reason') or '失败'))
        send('粉象生活每日任务 v%s' % __version__, '\n'.join(lines))
    except Exception as e:
        say('通知发送失败：%s' % friendly_error(e))


# ---------------------------------------------------------------------------
# 依赖自检（规范 6.5；本脚本无第三方依赖）
# ---------------------------------------------------------------------------

def _install_dep(mod):
    say('正在安装依赖：%s' % mod)
    cmds = [[sys.executable, '-m', 'pip', 'install', mod], [sys.executable, '-m', 'pip', 'install', '--user', mod]]
    for cmd in cmds:
        try:
            subprocess.run(cmd, timeout=180, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except Exception:
            continue
        if importlib.util.find_spec(mod):
            return True
    return False


def ensure_deps():
    missing = [m for m in REQUIRED_DEPS if importlib.util.find_spec(m) is None]
    for mod in missing:
        if not _install_dep(mod):
            say('%s 缺少依赖：%s；请手动 pip install %s' % (BAD, mod, mod))
            return False
    for mod in OPTIONAL_DEPS:
        if importlib.util.find_spec(mod) is None:
            say('提示：可选依赖 %s 未安装，继续运行' % mod)
    return True


# ---------------------------------------------------------------------------
# 主流程（规范 8）
# ---------------------------------------------------------------------------

def main():
    ensure_utf8_stdio()
    if not ensure_deps():
        return 1
    args = sys.argv[1:]
    if '--help' in args or '-h' in args:
        say('用法：fxs_renwu.py [--no-withdraw] [--check | --update [--force]]')
        say('默认运行即执行签到/任务/领奖并自动提现；青龙面板任务命令只填 task fxs_renwu.py，开关通过环境变量配置。')
        return 0
    known = {'--no-withdraw', '--update', '-u', '--check', '--force'}
    unknown = [a for a in args if a not in known]
    if unknown:
        say(cut('%s 未知参数：%s（用法：fxs_renwu.py [--no-withdraw] [--check | --update [--force]]）' % (
            BAD, ' '.join(unknown)), WIDTH - 1))
        return 2
    if '--update' in args or '-u' in args:
        return check_update(write=True, force='--force' in args)
    if '--check' in args:
        return check_update(write=False)
    if '--force' in args:
        say(cut('%s --force 只能与 --update 一起使用' % BAD, WIDTH - 1))
        return 2

    check_update(write=True, quiet=True)   # 启动时自动检查；网络失败静默跳过，不阻塞主流程
    show_notice()              # 失败静默

    no_withdraw = ('--no-withdraw' in args) or (
        (os.environ.get('FXS_NO_WITHDRAW', '') or '').strip().lower() in ('1', 'true', 'yes', 'on'))
    try:
        accounts = parse_accounts()
    except ValueError as e:
        say(cut('%s 配置解析失败：%s' % (BAD, friendly_error(e)), WIDTH - 1))
        return 1
    if not accounts:
        say(cut('%s 未配置凭据：请设置 FXS_TOKEN / FXS_H5_TOKEN / FXS_UID / FXS_DID，或提供 FXS_CONFIG_FILE / fx_token.json' % BAD, WIDTH - 1))
        return 1
    try:
        _sign_api_config()
    except SignApiError as e:
        say(cut('%s %s' % (BAD, friendly_error(e)), WIDTH - 1))
        return 1

    say(paint('▸ 粉象生活每日任务 v%s' % __version__, '1'))
    results = []
    started = time.time()
    for i, acc in enumerate(accounts, start=1):
        polite_sleep()
        reporter = _LiveReporter()
        result = {'index': i, 'display': '', 'ok': False, 'reason': '',
                  'actions': [], 'notes': [], 'withdraw_states': {}}
        try:
            result = run_account(acc, i, withdraw=not no_withdraw, reporter=reporter, result=result)
        except KeyboardInterrupt:
            raise
        except Exception as e:
            # 保留异常前已经实时打印并写入 result 的动作/备注，避免汇总丢失已执行事实
            result['ok'] = False
            result['reason'] = '未处理异常：%s' % friendly_error(e)
        reporter.finish(result)
        results.append(result)
    ok, bad = print_summary(results, time.time() - started)
    try:
        remark_msg = sync_env_remarks(results)
    except Exception as e:
        remark_msg = '%s 备注同步失败：%s' % (BAD, friendly_error(e))
    if remark_msg:
        say(cut(remark_msg, WIDTH - 1))
    notify_results(results, ok, bad)
    return 0 if ok > 0 else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say('%s 已中断' % WAIT)
        sys.exit(130)
