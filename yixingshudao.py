# -*- coding: utf-8 -*-
# 公众号:哆啦a梦的藏宝箱
# TG频道:https://t.me/TLtoulu
# cron: 7 8 * * *
"""
易行蜀道签到

接口  ：POST https://sdjtsjf.shudaodsj.com/api/benefit/check-in/user/submit
说明  ：同一天重复提交只会返回当天已有的签到记录，不会重复发积分，
        所以脚本一天跑多次是安全的。
入口  ：微信小程序「易行蜀道」→ 签到入口 → 每日签到
依赖  ：无（仅标准库）

环境变量
--------
SDJTSJF_TOKEN   必填。账号令牌（抓包里的 Authorization: Bearer xxx 的 xxx 部分）。
                多账号用 @ 或 # 分割，例如：token1@token2#token3
SDJ_DELAY_MIN   可选。账号之间的最小随机延迟（秒），默认 2
SDJ_DELAY_MAX   可选。账号之间的最大随机延迟（秒），默认 5
SDJ_TIMEOUT     可选。单次请求超时（秒），默认 20
QL_DB           可选。本地配置，无需接口获取。青龙面板 SQLite 数据库路径；默认 ${QL_DIR:-/ql}/data/db/database.sqlite，仅在文件存在（青龙容器内运行）时启用备注同步

自动更新
--------
python3 yixingshudao.py --update   # 有新版就下载替换，没有就提示已是最新
python3 yixingshudao.py --check    # 只检查不写入
python3 yixingshudao.py --update --force   # 版本号相同也强制覆盖

青龙用法：把本文件放到脚本目录，定时任务填 `task yixingshudao.py`

备注同步：在青龙面板内运行时，脚本取到脱敏账号名（123****1234 或脱敏昵称）后直接更新本地 SQLite 数据库 Envs 表：把本次使用的凭据环境变量 SDJTSJF_TOKEN 的 remarks 字段改为「易行蜀道：账号名」，多账号用「、」连接（如 易行蜀道：131****0936、138****5678）；只改备注列，不调用任何外部接口。本地运行时找不到数据库文件则静默跳过；失败只提示、不改变退出码。
"""

import os
import re
import sys
import json
import time
import http.client
import base64
import random
import shutil
import sqlite3
import unicodedata
import importlib.util
import subprocess
import urllib.error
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

__version__ = '1.0.6'

API_BASE = os.getenv('SDJ_API_BASE', 'https://sdjtsjf.shudaodsj.com/api').rstrip('/')
APPID = os.getenv('SDJ_APPID', 'wxae3aa873b2dfd3b9')
HWUP = os.getenv('SDJ_HWUP', '2026-12-10')
TENANT_ID = os.getenv('SDJ_TENANT_ID', '1')
TIMEOUT = int(os.getenv('SDJ_TIMEOUT', '20') or 20)

UPDATE_REPO = 'Doraemon-6/doraemon-ql'
UPDATE_BRANCH = 'main'
REPO_WEB_URL = 'https://github.com/{}.git'.format(UPDATE_REPO)
RAW_BASE = 'https://raw.githubusercontent.com/{}/{}/'.format(UPDATE_REPO, UPDATE_BRANCH)
CONFIG_URL = RAW_BASE + 'version.json'
NOTICE_URL = RAW_BASE + 'notice.json'
NOTICE_FLAG = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.notice_version')
UPDATE_RAW_URL = (os.getenv('SDJ_RAW_URL') or '').strip()
UPDATE_TOKEN = (os.getenv('SDJ_GITHUB_TOKEN') or '').strip()


def script_name_from_path(path):
    """从脚本路径取注册表节点名；兼容青龙编辑器的 .swap 临时运行文件。"""
    stem = os.path.splitext(os.path.basename(path))[0]
    if stem.endswith('.swap'):
        stem = stem[:-5]
    return stem


SCRIPT_NAME = script_name_from_path(__file__)

REQUIRED_DEPS = {}
OPTIONAL_DEPS = {'notify': None}

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/144.0.0.0 Safari/537.36 MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI '
      'MiniProgramEnv/Windows WindowsWechat/WMPF WindowsWechat(0x63090a13) '
      'UnifiedPCWindowsWechat(0xf254210b) XWEB/26318')


def _use_color():
    if os.getenv('NO_COLOR') or not sys.stdout.isatty():
        return False
    if os.name == 'nt':
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
        except Exception:
            return False
    return True


COLOR = _use_color()


def term_width():
    for name in ('SDJ_WIDTH', 'COLUMNS'):
        raw = (os.getenv(name) or '').strip()
        if raw.isdigit():
            return max(24, min(int(raw), 120))
    try:
        width = shutil.get_terminal_size(fallback=(80, 24)).columns
    except Exception:
        width = 80
    return max(24, min(width, 120))


WIDTH = term_width()
CIRCLED = '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'


def paint(text, code):
    return '\033[{}m{}\033[0m'.format(code, text) if COLOR else text


def say(text=''):
    print(text, flush=True)


def section(title):
    """分段标题：▸ 标题（取代横线分隔，手机与电脑显示一致）。"""
    say(' ' + paint('▸ ' + str(title), '1'))


def dwidth(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1 for ch in str(text))


def pad(text, width):
    text = str(text)
    return text + ' ' * max(0, width - dwidth(text))


def cut(text, width):
    text = str(text)
    if dwidth(text) <= width:
        return text
    out, used = '', 0
    for ch in text:
        step = 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1
        if used + step > max(1, width - 1):
            break
        out += ch
        used += step
    return out + '…'


def fit(candidates):
    for text in candidates:
        if dwidth(text) <= WIDTH - 3:
            return text
    return candidates[-1]


def mark(index):
    return CIRCLED[index - 1] if 1 <= index <= 20 else '({})'.format(index)


def now_text():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def fmt_duration(seconds):
    seconds = int(round(seconds))
    if seconds < 60:
        return '{} 秒'.format(seconds)
    return '{} 分 {} 秒'.format(seconds // 60, seconds % 60)


def fmt_points(value):
    if value is None:
        return '—'
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    return str(int(num)) if num == int(num) else '{:.2f}'.format(num)


def _ensure_deps(deps, optional=False):
    missing = []
    for mod, pkg in deps.items():
        if importlib.util.find_spec(mod) is None:
            missing.append((mod, pkg or mod))
    if not missing:
        return True

    for mod, pkg in missing:
        say('… 缺少依赖 {}，正在安装 {}'.format(mod, pkg))
        try:
            subprocess.check_call(
                [sys.executable, '-m', 'pip', 'install', '--quiet', pkg],
                stdout=subprocess.DEVNULL,
            )
        except Exception:
            try:
                subprocess.check_call(
                    [sys.executable, '-m', 'pip', 'install', '--quiet', '--user', pkg],
                    stdout=subprocess.DEVNULL,
                )
            except Exception as e:
                if optional:
                    say('  可选依赖 {} 安装失败：{}'.format(pkg, friendly_error(e)))
                    continue
                say('✗ 依赖 {} 安装失败：{}'.format(pkg, friendly_error(e)))
                return False

    still = [m for m in deps if importlib.util.find_spec(m) is None]
    if still:
        if optional:
            say('  可选依赖仍缺失：{}'.format(', '.join(still)))
            return True
        say('✗ 依赖仍缺失：{}'.format(', '.join(still)))
        return False
    return True


def ensure_deps():
    if not _ensure_deps(REQUIRED_DEPS, optional=False):
        return False
    _ensure_deps(OPTIONAL_DEPS, optional=True)
    return True


def version_tuple(text):
    nums = re.findall(r'\d+', str(text))
    return tuple(int(x) for x in nums[:3]) if nums else (0,)


def _cache_bust(url):
    """给 raw.githubusercontent.com 地址加时间戳，绕过 CDN 旧缓存。"""
    sep = '&' if '?' in url else '?'
    return '{}{}t={}'.format(url, sep, int(time.time() * 1000))


META_FETCH_ATTEMPTS = 2  # version.json / notice.json 这类元数据：重试次数
META_FETCH_TIMEOUT = 3   # 元数据单次超时（秒）；脚本本体下载仍走默认 TIMEOUT
META_FETCH_BUDGET = 5    # 元数据单次抓取的总墙钟预算（秒），各阶段超时不叠加


def fetch_remote(url, attempts=15, timeout=TIMEOUT, budget=None):
    """更新/公告文本下载；校验长度并用 Range 断点续传，避免 IncompleteRead。"""
    request_url = _cache_bust(url)
    base_headers = {
        'User-Agent': UA,
        'Cache-Control': 'no-cache',
        'Accept-Encoding': 'identity',
    }
    if UPDATE_TOKEN and 'github' in url:
        base_headers['Authorization'] = 'Bearer ' + UPDATE_TOKEN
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
                    try:
                        expected = int(resp.headers.get('Content-Length'))
                    except (TypeError, ValueError):
                        expected = None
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
                return b''.join(parts).decode('utf-8', 'replace')
            last_error = IOError('下载不完整：{}/{} 字节'.format(received, expected))
        except urllib.error.HTTPError as e:
            if e.code == 416 and received:
                return b''.join(parts).decode('utf-8', 'replace')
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


def load_remote():
    if UPDATE_RAW_URL:
        try:
            text = fetch_remote(UPDATE_RAW_URL, attempts=META_FETCH_ATTEMPTS, timeout=META_FETCH_TIMEOUT, budget=META_FETCH_BUDGET)
        except Exception as e:
            return None, '', '', '拉取失败：{}'.format(friendly_error(e))
        m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", text)
        if not m:
            return None, '', '', '远端文件里找不到 __version__'
        return m.group(1), UPDATE_RAW_URL, '', ''

    try:
        cfg = json.loads(fetch_remote(CONFIG_URL, attempts=META_FETCH_ATTEMPTS, timeout=META_FETCH_TIMEOUT, budget=META_FETCH_BUDGET))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None, '', '', 'version.json 不存在（HTTP 404）'
        return None, '', '', '读取 version.json 失败：HTTP {}'.format(e.code)
    except Exception as e:
        return None, '', '', '读取 version.json 失败：{}'.format(friendly_error(e))
    if not isinstance(cfg, dict):
        return None, '', '', 'version.json 不是合法的 JSON 对象'
    node = cfg.get(SCRIPT_NAME)
    if not isinstance(node, dict):
        return None, '', '', 'version.json 缺少脚本节点 {}'.format(SCRIPT_NAME)
    version = str(node.get('version') or '').strip()
    if not version:
        return None, '', '', 'version.json 缺少脚本节点 {} 的 version 字段'.format(SCRIPT_NAME)
    if not re.match(r'^\d+\.\d+\.\d+$', version):
        return None, '', '', 'version.json 中 {} 的 version 格式无效'.format(SCRIPT_NAME)
    url = str(node.get('url') or '').strip()
    expected_url = RAW_BASE + SCRIPT_NAME + '.py'
    if url != expected_url:
        return None, '', '', 'version.json 中 {} 的 url 不是本脚本地址'.format(SCRIPT_NAME)
    note = str(node.get('note') or '').strip()
    return version, url, note, ''


def check_update(write=True, force=False):
    say(' ' + paint('检查更新 · 当前 v{}'.format(__version__), '1'))
    if UPDATE_RAW_URL:
        source = cut(UPDATE_RAW_URL, WIDTH - 5)
    else:
        source = cut('仓库源 ' + REPO_WEB_URL, WIDTH - 5)
    say(paint(' ' + source, '2'))

    remote_version, script_url, note, err = load_remote()
    if err:
        say(paint(' ✗ ' + err, '31'))
        return 1
    if note:
        say(paint(' 说明 ' + cut(note, WIDTH - 6), '2'))

    if not force and version_tuple(remote_version) <= version_tuple(__version__):
        say(paint(' ✓ 已是最新版本 v{}'.format(__version__), '32'))
        return 0

    if not write:
        say(paint(' ↑ 有新版 v{}（当前 v{}），加 --update 即可更新'.format(
            remote_version, __version__), '33'))
        return 0

    text = ''
    m = None
    for attempt in range(3):
        try:
            text = fetch_remote(script_url)
        except Exception as e:
            say(paint('✗ 脚本下载失败：{}'.format(friendly_error(e)), '31'))
            return 1
        m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", text)
        if m and m.group(1) == remote_version:
            break
        if attempt < 2:
            time.sleep(1.0)

    if not m:
        say(paint('✗ 下载到的脚本里找不到 __version__，放弃更新', '31'))
        return 1
    if m.group(1) != remote_version:
        say(paint('✗ 版本对不上：version.json 写 {}，脚本里是 {}，放弃更新'.format(
            remote_version, m.group(1)), '31'))
        return 1

    path = os.path.abspath(__file__)
    tmp = path + '.new'
    try:
        with open(tmp, 'wb') as f:
            f.write(text.encode('utf-8'))
        shutil.copyfile(path, path + '.bak')
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o755)
        except Exception:
            pass
    except Exception as e:
        say(paint('✗ 写入失败：{}'.format(friendly_error(e)), '31'))
        try:
            os.remove(tmp)
        except Exception:
            pass
        return 1

    say(paint('✓ 已更新 v{} → v{}，旧版备份在 {}'.format(
        __version__, remote_version, os.path.basename(path) + '.bak'), '32'))
    return 0


def fetch_notice():
    try:
        data = json.loads(fetch_remote(NOTICE_URL, attempts=META_FETCH_ATTEMPTS, timeout=META_FETCH_TIMEOUT, budget=META_FETCH_BUDGET))
        return str(data.get('version', '')), str(data.get('content', ''))
    except Exception:
        return '', ''


def render_md_line(line):
    line = line.strip()
    if not line:
        return ''
    line = line.lstrip('#').strip()
    if line.startswith('- ') or line.startswith('* '):
        line = '· ' + line[2:].strip()
    line = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1 (\2)', line)
    line = line.replace('**', '').replace('__', '')
    return line


def show_notice():
    version, content = fetch_notice()
    if not content:
        return
    try:
        if version and os.path.exists(NOTICE_FLAG):
            with open(NOTICE_FLAG, encoding='utf-8') as f:
                if f.read().strip() == version:
                    return
        section('公告')
        for line in content.splitlines():
            rendered = render_md_line(line)
            if rendered:
                say('     {}'.format(cut(rendered, WIDTH - 5)))
        if version:
            with open(NOTICE_FLAG, 'w', encoding='utf-8') as f:
                f.write(version)
    except Exception:
        pass


def parse_tokens():
    raw = os.getenv('SDJTSJF_TOKEN', '').strip()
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


def parse_delay():
    try:
        lo = float(os.getenv('SDJ_DELAY_MIN', '2') or 2)
        hi = float(os.getenv('SDJ_DELAY_MAX', '5') or 5)
    except ValueError:
        lo, hi = 2.0, 5.0
    lo = max(1.0, lo)
    hi = max(lo, hi)
    return lo, hi


def jwt_payload(token):
    try:
        seg = token.split('.')[1]
        seg += '=' * (-len(seg) % 4)
        return json.loads(base64.urlsafe_b64decode(seg).decode('utf-8'))
    except Exception:
        return {}


def mask_phone(text):
    text = str(text or '').strip()
    if len(text) >= 11 and text.isdigit():
        return text[:3] + '****' + text[-4:]
    return text


def mask_nickname(text):
    """昵称脱敏：长度 >=3 保留首尾，中间 ***；2 字保留首字；1 字 *。"""
    s = str(text or '').strip()
    if len(s) >= 3:
        return s[0] + '***' + s[-1]
    if len(s) == 2:
        return s[0] + '*'
    if len(s) == 1:
        return '*'
    return ''


def pick_name(payload, profile, index):
    nick = mask_nickname((profile or {}).get('nickname'))
    phone = str((profile or {}).get('phone') or (profile or {}).get('username') or '').strip()
    if nick and phone:
        return '{}·{}'.format(nick, mask_phone(phone))
    if nick:
        return nick
    if phone:
        return mask_phone(phone)
    sub = str(payload.get('sub') or payload.get('username') or '').strip()
    return mask_phone(sub) if sub else '账号{}'.format(index)


# ---------------------------------------------------------------------------
# 青龙环境变量备注同步（本地 SQLite；只改 Envs.remarks，不调用外部接口）
# ---------------------------------------------------------------------------

REMARK_ENV_NAMES = ('SDJTSJF_TOKEN',)
REMARK_PROJECT = '易行蜀道'


def _ql_db_path():
    explicit = (os.getenv('QL_DB') or '').strip().strip('"').strip("'")
    if explicit:
        return explicit
    root = (os.getenv('QL_DIR') or '').strip() or '/ql'
    return os.path.join(root, 'data', 'db', 'database.sqlite')


def remark_env_names():
    """本次实际生效的凭据环境变量名；值来自凭据文件或命令行时返回空列表。"""
    return [name for name in REMARK_ENV_NAMES if (os.getenv(name) or '').strip()]


def remark_account_names(results):
    """汇总本次成功取得的脱敏显示名，去重保序；序号回退值不计入。"""
    names, seen = [], set()
    for result in results or []:
        name = re.sub(r'\s+', ' ', str((result or {}).get('name') or '')).strip()
        if not name or re.fullmatch(r'\(\d+\)', name) or re.fullmatch(r'账号\d+', name) or name == '未知账号' or name in seen:
            continue
        seen.add(name)
        names.append(name)
    return names


def sync_env_remarks(results):
    """把本次取到的脱敏账号名写入青龙环境变量「备注」（Envs.remarks）。

    青龙面板与脚本在同一容器/主机本地运行，直接改本地 SQLite 即可，无需任何 HTTP 调用。
    返回一行状态文本；未在青龙环境运行、无需变更时返回空串；失败不抛异常、不影响退出码。
    """
    names = remark_account_names(results)
    targets = remark_env_names()
    if not names or not targets:
        return ''
    db_path = _ql_db_path()
    if not os.path.isfile(db_path):
        return ''
    remark = '{}：{}'.format(REMARK_PROJECT, '、'.join(names))
    placeholders = ','.join('?' for _ in targets)
    try:
        conn = sqlite3.connect(db_path, timeout=10)
    except sqlite3.Error as e:
        return '✗ 备注同步失败：打开青龙数据库失败（{}）'.format(friendly_error(e))
    try:
        with conn:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='Envs'").fetchone()
            if not has_table:
                return '… 备注同步跳过：青龙数据库缺少 Envs 表'
            cols = {row[1] for row in conn.execute('PRAGMA table_info(Envs)').fetchall()}
            if 'remarks' not in cols or 'name' not in cols:
                return '… 备注同步跳过：Envs 表缺少 remarks 字段'
            rows = conn.execute(
                'SELECT id, name, remarks FROM Envs WHERE name IN ({})'.format(placeholders), targets).fetchall()
            if not rows:
                return '… 备注同步跳过：青龙环境变量中未找到 {}'.format('、'.join(targets))
            changed = []
            for env_id, env_name, old in rows:
                if (old or '') == remark:
                    continue
                cur = conn.execute('UPDATE Envs SET remarks = ? WHERE id = ? AND name = ?',
                                   (remark, env_id, env_name))
                if cur.rowcount and str(env_name) not in changed:
                    changed.append(str(env_name))
        if changed:
            return '✓ 备注已同步 → {}'.format(remark)
        return ''
    except sqlite3.Error as e:
        return '✗ 备注同步失败：{}'.format(friendly_error(e))
    finally:
        conn.close()


def build_headers(token, openid):
    headers = {
        'appid': APPID,
        'Authorization': 'Bearer ' + token,
        'TENANT-ID': TENANT_ID,
        'CLIENT-TOC': 'Y',
        'hwup-version': HWUP,
        'xweb_xhr': '1',
        'Accept': '*/*',
        'Referer': 'https://servicewechat.com/{}/57/page-frame.html'.format(APPID),
        'User-Agent': UA,
        'Accept-Language': 'zh-CN,zh;q=0.9',
    }
    if openid:
        headers['openid'] = openid
    return headers


def http_json(method, path, headers, body=None):
    url = API_BASE + path
    data = None
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers = dict(headers)
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode('utf-8', 'replace')
            status = resp.getcode()
    except urllib.error.HTTPError as e:
        raw = e.read().decode('utf-8', 'replace')
        status = e.code
    except Exception as e:
        return 0, None, friendly_error(e)
    try:
        return status, json.loads(raw), raw
    except Exception:
        return status, None, raw


TOKEN_INVALID_HINTS = (
    '用户信息不存在', '用户不存在', '获取当前用户信息失败', '登录已过期', '登录过期',
    '令牌失效', '令牌已过期', '未登录', '登录失效', '重新登录', 'token不能为空',
    'usertoken', 'user token', '访问受限', '登录受限',
)


def is_token_invalid_message(msg):
    """判断业务提示是否属于登录态/令牌失效（服务端可能返回 HTTP 200 + 业务码 1）。"""
    text = str(msg or '').strip().lower()
    return bool(text) and any(hint in text for hint in TOKEN_INVALID_HINTS)


def fetch_profile_result(headers):
    """读取个人资料；返回 (profile, 令牌失效原因)。"""
    status, data, _ = http_json('GET', '/app/appuser/info', headers)
    if status in (401, 424):
        return {}, 'token 已失效（HTTP {}）'.format(status)
    if status == 200 and isinstance(data, dict):
        app_user = (data.get('data') or {}).get('appUser') if isinstance(data.get('data'), dict) else None
        if isinstance(app_user, dict) and app_user:
            return app_user, ''
        msg = str(data.get('msg') or data.get('message') or '').strip()
        if data.get('code') not in (0, None) and is_token_invalid_message(msg):
            return {}, 'token 已失效（业务码 {}：{}）'.format(data.get('code'), msg)
    return {}, ''


def fetch_profile(headers):
    return fetch_profile_result(headers)[0]


def fetch_points(headers):
    status, data, _ = http_json('GET', '/benefit/user-points/current', headers)
    if status == 200 and isinstance(data, dict):
        info = data.get('data')
        if isinstance(info, dict):
            return info
    return None


def account_label(result, index=None):
    """返回账号显示名；没有名字时回退括号序号 (N)。"""
    name = str((result or {}).get('name') or '').strip()
    if name:
        return name
    no = (result or {}).get('index') or index
    return '({})'.format(no) if no else '账号'


def print_head(index, name):
    say(' ' + paint('▸ ' + cut(account_label({'name': name, 'index': index}), WIDTH - 4), '1'))


def print_fail(msg):
    say('    ' + paint('✗', '31') + ' ' + msg)


def run_account(token, index):
    payload = jwt_payload(token)
    openid = payload.get('open_id')
    result = {'index': index, 'name': pick_name(payload, {}, index), 'ok': False, 'msg': '',
              'days': None, 'round': None, 'points': None, 'balance': None}

    exp = payload.get('exp')
    if isinstance(exp, int) and exp < int(time.time()):
        result['msg'] = '账号已过期（{}），请重新抓包替换 SDJTSJF_TOKEN 中对应 token'.format(
            time.strftime('%Y-%m-%d %H:%M', time.localtime(exp)))
        print_head(index, result['name'])
        print_fail(result['msg'])
        return result

    headers = build_headers(token, openid)
    profile, profile_reason = fetch_profile_result(headers)
    result['name'] = pick_name(payload, profile, index)
    name = result['name']
    print_head(index, name)
    if profile_reason:
        result['msg'] = '{}，请重新抓包替换 SDJTSJF_TOKEN 中对应 token'.format(profile_reason)
        print_fail(result['msg'])
        return result

    status, data, raw = http_json('POST', '/benefit/check-in/user/submit', headers, body={})
    if status in (401, 424):
        result['msg'] = 'token 已失效（HTTP {}），请重新抓包替换 SDJTSJF_TOKEN 中对应 token'.format(status)
        print_fail(result['msg'])
        return result
    if status != 200 or not isinstance(data, dict):
        result['msg'] = '响应异常（HTTP {}）{}'.format(status, (raw or '')[:120])
        print_fail(result['msg'])
        return result

    body = data.get('data') or {}
    if data.get('code') != 0 or not body.get('success'):
        msg = str(data.get('msg') or '').strip()
        if is_token_invalid_message(msg):
            result['msg'] = 'token 已失效（业务码 {}：{}），请重新抓包替换 SDJTSJF_TOKEN 中对应 token'.format(data.get('code'), msg)
        else:
            result['msg'] = '签到未成功，code={} {}'.format(data.get('code'), msg)
        print_fail(result['msg'].strip())
        return result

    reward = body.get('reward') or {}
    result['ok'] = True
    result['round'] = reward.get('roundDay')
    result['points'] = reward.get('pointsAmount')
    date_full = str(body.get('checkInDate') or '')
    date_short = date_full[5:] if len(date_full) >= 10 else date_full
    detail = fit([
        '签到成功   {}   第 {} 天   +{} 积分'.format(date_full, result['round'], result['points']),
        '签到成功   {} · 第 {} 天 · +{} 积分'.format(date_short, result['round'], result['points']),
        '成功 {} · 第{}天 · +{}'.format(date_short, result['round'], result['points']),
    ])
    say('    ' + paint('✓', '32') + ' ' + detail)

    time.sleep(random.uniform(1.0, 3.0))
    st2, d2, _ = http_json('GET', '/benefit/check-in/user/overview', headers)
    if st2 == 200 and isinstance(d2, dict) and isinstance(d2.get('data'), dict):
        ov = d2['data']
        if ov.get('continuousDays') is not None:
            result['days'] = ov.get('continuousDays')
        today = [x for x in (ov.get('rewardConfigs') or []) if x.get('date') == body.get('checkInDate')]
        if today and result['round'] is None:
            result['round'] = today[0].get('roundDay')
        say(paint('    连续签到 {} 天'.format(
            result['days'] if result['days'] is not None else '-'), '2'))

    time.sleep(random.uniform(1.0, 2.0))
    points = fetch_points(headers)
    if points is not None:
        result['balance'] = points.get('totalBalance')
        say(paint('    当前积分 {}'.format(fmt_points(result['balance'])), '2'))
    return result


def print_summary(results, seconds):
    ok = [r for r in results if r['ok']]
    bad = [r for r in results if not r['ok']]
    labels = [account_label(r) for r in results]
    name_w = max([dwidth('账号')] + [dwidth(x) for x in labels]) + 2
    table_mode = (7 + name_w + 8 + 7 + 7 + 9) <= WIDTH

    say()
    section('汇总')
    say(' {} · {} · 用时 {}'.format(
        paint('成功 {}'.format(len(ok)), '32' if ok else '2'),
        paint('失败 {}'.format(len(bad)), '31' if bad else '32'),
        fmt_duration(seconds)))
    say()

    if table_mode:
        say(paint(' 状态  ' + pad('账号', name_w) + pad('连续', 8) + pad('本轮', 7) + pad('今日', 7) + '余额', '1'))
        for r, label in zip(results, labels):
            if r['ok']:
                say(' ' + paint('✓', '32') + '     '
                    + pad(label, name_w)
                    + pad('{} 天'.format(r['days']) if r['days'] is not None else '—', 8)
                    + pad(r['round'] if r['round'] is not None else '—', 7)
                    + pad('+{}'.format(r['points'] if r['points'] is not None else '—'), 7)
                    + fmt_points(r['balance']))
            else:
                say(' ' + paint('✗', '31') + '     '
                    + pad(label, name_w) + pad('—', 8) + pad('—', 7) + pad('—', 7) + '—')
        if bad:
            say()
            say(paint(' 失败原因', '1'))
            for r, label in zip(results, labels):
                if not r['ok']:
                    say('     · ' + pad(label, name_w) + r['msg'])
    else:
        for r, label in zip(results, labels):
            if r['ok']:
                say(' ' + paint('✓', '32') + ' ' + paint(cut(label, WIDTH - 3), '1'))
                say('    ' + fit([
                    '连续 {} 天 · 第 {} 天 · +{} · 余额 {}'.format(
                        r['days'] if r['days'] is not None else '—',
                        r['round'] if r['round'] is not None else '—',
                        r['points'] if r['points'] is not None else '—',
                        fmt_points(r['balance'])),
                    '连续{}天 · 第{}天 · +{} · 余{}'.format(
                        r['days'] if r['days'] is not None else '—',
                        r['round'] if r['round'] is not None else '—',
                        r['points'] if r['points'] is not None else '—',
                        fmt_points(r['balance'])),
                    '连续{}天 +{} 余{}'.format(
                        r['days'] if r['days'] is not None else '—',
                        r['points'] if r['points'] is not None else '—',
                        fmt_points(r['balance'])),
                ]))
            else:
                say(' ' + paint('✗', '31') + ' ' + paint(cut(label, WIDTH - 3), '1'))
                say('    ' + paint(r['msg'], '2'))
    return ok, bad


def failure_lines(results):
    """失败通知行：脱敏账号名 + 失败原因。"""
    return ['{}  {}'.format(account_label(r), r.get('msg') or '失败')
            for r in results if not r.get('ok')]


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception as e:
        say(paint('通知未发送：{}'.format(friendly_error(e)), '2'))


def main():
    if not ensure_deps():
        return 1

    args = sys.argv[1:]
    if '--update' in args or '-u' in args:
        return check_update(write=True, force='--force' in args)
    if '--check' in args:
        return check_update(write=False)

    check_update(write=True)
    show_notice()
    say()

    started = time.time()
    tokens = parse_tokens()
    if not tokens:
        say(paint('✗ 未配置环境变量 SDJTSJF_TOKEN，多账号用 @ 或 # 分割', '31'))
        return 1

    lo, hi = parse_delay()
    say(' ' + paint('▸ 易行蜀道 · 每日签到', '1;36'))
    info = ' {} · {} 个账号 · 间隔 {:.0f}~{:.0f} 秒'.format(now_text(), len(tokens), lo, hi)
    if dwidth(info) <= WIDTH:
        say(paint(info, '2'))
    else:
        say(paint(' ' + now_text(), '2'))
        say(paint(' {} 个账号 · 间隔 {:.0f}~{:.0f} 秒'.format(len(tokens), lo, hi), '2'))
    say()

    results = []
    for i, token in enumerate(tokens, start=1):
        if i > 1:
            say()
            delay = random.uniform(lo, hi)
            say(paint('   … 等待 {:.1f} 秒后切换账号'.format(delay), '2'))
            time.sleep(delay)
        else:
            time.sleep(random.uniform(1.0, 3.0))
        try:
            results.append(run_account(token, i))
        except Exception as e:
            results.append({'index': i, 'name': '账号{}'.format(i), 'ok': False,
                            'msg': friendly_error(e),
                            'days': None, 'round': None, 'points': None, 'balance': None})
            print_head(i, '账号{}'.format(i))
            print_fail('运行异常 {}'.format(friendly_error(e)))

    ok, bad = print_summary(results, time.time() - started)

    try:
        remark_msg = sync_env_remarks(results)
    except Exception as e:
        remark_msg = '✗ 备注同步失败：{}'.format(friendly_error(e))
    if remark_msg:
        say(cut(remark_msg, WIDTH - 1))

    if bad:
        lines = failure_lines(bad)
        notify('易行蜀道签到：{}个失败'.format(len(bad)),
               '成功 {} / 失败 {}\n\n{}'.format(len(ok), len(bad), '\n'.join(lines)))
    elif len(ok) > 1:
        notify('易行蜀道签到：全部成功',
               '\n'.join('{}  连续 {} 天'.format(account_label(r), r['days']) for r in ok))

    return 0 if ok else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say('已手动中断')
        sys.exit(130)
