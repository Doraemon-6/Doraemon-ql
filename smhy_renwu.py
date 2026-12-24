#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 公众号:哆啦a梦的藏宝箱
# TG频道:https://t.me/TLtoulu
# cron: 22 8 * * *
"""
森马会员社区每日任务

接口  ：https://semir-ym.ezrpro.com/api/saas/...（明文 HTTPS JSON + Authorization: <token>，无签名、无加密）
说明  ：自动完成森马会员社区任务中心的点赞、分享、评论、发帖。
        点赞/分享即时到账；评论/发帖需平台审核，审核通过后才计积分，脚本只负责按每日上限提交并记录待审核数量。
入口  ：微信小程序「森马会员」→ 底部「社区」→「任务」；或 会员中心 → 积分 → 任务
依赖  ：Python 3 标准库（无第三方包）；发帖文案与配图在运行时从公开在线接口获取
备注  ：推荐配置 SEMIR_UNION_ID：每次运行由脚本调 POST https://semir-ym.ezrpro.com/api/saas/login/plugAuth 换取新 token，无需手工抓包 token。
        也可只配 SEMIR_TOKEN。两者二选一：配置了 SEMIR_UNION_ID 时不再读取 SEMIR_TOKEN，不会合并成多个账号，也不互相兜底。
        首次发帖 +20（共 1 次）；每日发帖 +5/篇（3 篇）；每日评论 +1/条（5 条）；帖子分享 +1/次（5 次）；帖子点赞 +1/次（5 次）。
        发帖文案：Hitokoto 一言 / XYGENG 一句（随机取句，自动回退）；配图：Picsum / Pollinations / Pexels（可选）。
        积分口径：对外显示会员总积分（memberData/searchPoint）；社区积分仅用于任务奖励和内部核算。
        多账号：SEMIR_UNION_ID / SEMIR_TOKEN 用 @ 或 # 分割；待审核记录按账号哈希隔离，互不占用额度。

环境变量
--------
SEMIR_UNION_ID         推荐。获取：主包登录 POST https://wxa-tp.ezrpro.com/myvip/Base/User/WxAppOnLoginNew 响应 Result.UnionId
                       （或抓包社区 POST https://semir-ym.ezrpro.com/api/saas/trace 的请求体 unionId）；社区 unionId，多账号用 @ 或 # 分割；
                       配置后每次运行自动换新 token，优先于 SEMIR_TOKEN（配置后不再读取后者）
SEMIR_TOKEN            可选（仅在未配置 SEMIR_UNION_ID 时生效）。获取：POST https://semir-ym.ezrpro.com/api/saas/login/plugAuth
                       响应 data.token（或抓包任一已登录社区请求的 Authorization 请求头原值，不是 Bearer）；多账号用 @ 或 # 分割
SEMIR_ACTIONS          可选。执行动作，逗号分割：like,share,comment,post；默认全部
SEMIR_POST_MAX         可选。本次最多发布图片帖数量，默认按服务端当日剩余次数，设置后按该值（0-50）
SEMIR_COMMENT_MAX      可选。本次最多提交评论数量，默认按服务端当日剩余次数，设置后按该值（0-50）
SEMIR_TEXT_API         可选。文案接口：hitokoto（默认）或 xygeng；主接口失败自动尝试另一个
SEMIR_IMAGE_API        可选。图片接口：picsum（默认）、pollinations（AI 穿搭图）或 pexels（需 API Key）
SEMIR_IMAGE_QUERY      可选。pexels 搜索词，默认 fashion outfit
SEMIR_PEXELS_API_KEY   可选。SEMIR_IMAGE_API=pexels 时必填
SEMIR_POLLINATIONS_PROMPT 可选。Pollinations 英文绘图提示词；不填按 3 套穿搭提示轮换
SEMIR_MEDIA_DIR        可选。改用本地图片目录并上传到森马 OSS；不填时默认从在线图片接口获取 URL
SEMIR_STATE_FILE       可选。待审核提交记录文件；默认脚本同目录 .semir_state.json
SEMIR_TIMEOUT          可选。单次请求超时（秒），默认 20
SEMIR_DELAY_MIN        可选。写操作之间最小随机延迟（秒），默认 1
SEMIR_DELAY_MAX        可选。写操作之间最大随机延迟（秒），默认 2
SEMIR_SKIP_UPDATE      可选。设为 1 时跳过启动自更新（公告仍尝试获取）
SDJ_WIDTH              可选。输出宽度（40、80 等）；未设置时依次取 COLUMNS、终端宽度、80
COLUMNS                可选。SDJ_WIDTH 未设置时的输出宽度

运行
----
python3 smhy_renwu.py                    # 检查更新并执行全部未完成任务
python3 smhy_renwu.py --only like,share  # 只执行指定动作
python3 smhy_renwu.py --update           # 有新版就下载替换
python3 smhy_renwu.py --check            # 只检查更新，不写入
python3 smhy_renwu.py --update --force   # 版本号相同也强制覆盖

青龙用法：把 smhy_renwu.py 放到脚本目录，定时任务填 `task smhy_renwu.py`。
"""

import http.client
import hashlib
import importlib.util
import json
import mimetypes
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
import uuid
from datetime import datetime, timedelta, timezone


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


SCRIPT_PATH = os.path.abspath(__file__)
SCRIPT_DIR = os.path.dirname(SCRIPT_PATH)
SCRIPT_NAME = script_name_from_path(SCRIPT_PATH)
NOTICE_FLAG = os.path.join(SCRIPT_DIR, '.notice_version')


def _env_int(name, default):
    try:
        return int(str(os.getenv(name, '')).strip())
    except (TypeError, ValueError):
        return default


def _env_float(name, default):
    try:
        return float(str(os.getenv(name, '')).strip())
    except (TypeError, ValueError):
        return default


# 业务常量：森马会员（wxde522fb0c4ab74b8，社区插件包版本 238）
API_BASE = 'https://semir-ym.ezrpro.com'
APP_ID = 'wxde522fb0c4ab74b8'
MINI_VERSION = '238'
PLUGIN_APP_ID = 'wx00892178e2dbb3c0'
PLUGIN_VERSION = '238'
CST = timezone(timedelta(hours=8))

TIMEOUT = max(1, _env_int('SEMIR_TIMEOUT', 20))
INSTALL_TIMEOUT = 180
DELAY_MIN = max(0.0, _env_float('SEMIR_DELAY_MIN', 1.0))
DELAY_MAX = max(DELAY_MIN, _env_float('SEMIR_DELAY_MAX', 2.0))
def _opt_env_int(name):
    """可选环境变量上限：未设置返回 None（按服务端当日剩余次数），设置则按 0 以上的整数。"""
    raw = os.getenv(name, '')
    if raw is None or str(raw).strip() == '':
        return None
    try:
        return max(0, int(raw))
    except Exception:
        return None


POST_MAX = _opt_env_int('SEMIR_POST_MAX')
COMMENT_MAX = _opt_env_int('SEMIR_COMMENT_MAX')
STATE_PATH = (os.getenv('SEMIR_STATE_FILE', '') or '').strip() or os.path.join(SCRIPT_DIR, '.semir_state.json')
MEDIA_DIR_OVERRIDE = (os.getenv('SEMIR_MEDIA_DIR', '') or '').strip()
TEXT_API = (os.getenv('SEMIR_TEXT_API', '') or 'hitokoto').strip().lower()
IMAGE_API = (os.getenv('SEMIR_IMAGE_API', '') or 'picsum').strip().lower()
IMAGE_QUERY = (os.getenv('SEMIR_IMAGE_QUERY', '') or 'fashion outfit').strip()
PEXELS_API_KEY = (os.getenv('SEMIR_PEXELS_API_KEY', '') or '').strip()
POLLINATIONS_PROMPT = (os.getenv('SEMIR_POLLINATIONS_PROMPT', '') or '').strip()
ACTION_NAMES = ('like', 'share', 'comment', 'post')
VALID_ACTIONS = set(ACTION_NAMES)

_width = _env_int('SDJ_WIDTH', 0) or _env_int('COLUMNS', 0)
if not _width:
    _width = getattr(shutil.get_terminal_size((80, 24)), 'columns', 80)
WIDTH = max(24, min(int(_width), 120))

WECHAT_UA = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 '
    'MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI '
    'MiniProgramEnv/Windows WindowsWechat/WMPF WindowsWechat(0x63090a13) '
    'UnifiedPCWindowsWechat(0xf254210b) XWEB/26318'
)
UA_POOL = [
    WECHAT_UA,
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/144.0.0.0 Safari/537.36 MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI '
    'MiniProgramEnv/Windows WindowsWechat',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/126.0.0.0 Safari/537.36 MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI '
    'MiniProgramEnv/Windows WindowsWechat/WMPF WindowsWechat(0x63090c37)XWEB/14315',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/122.0.0.0 Safari/537.36 MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI '
    'MiniProgramEnv/Windows WindowsWechat/WMPF WindowsWechat(0x63090c2d)XWEB/11581',
]
VERSION_RE = re.compile(r"^__version__\s*=\s*['\"]([^'\"]+)['\"]", re.MULTILINE)

PATH_LOGIN = '/api/saas/login/plugAuth'
PATH_MEMBER_DETAIL = '/api/saas/member/detail'
PATH_TASK_LIST = '/api/saas/task/listForSaas'
PATH_COIN = '/api/saas/coin/ootdCoinData'
PATH_FEED = '/api/saas/outfit/getAllPage'
PATH_MY_POSTS = '/api/saas/outfit/getMyPage'
PATH_LIKE = '/api/saas/memberCollect/update'
PATH_COMMENT_ADD = '/api/saas/comment/outfitComments/add'
PATH_OUTFIT_SAVE = '/api/saas/outfit/save'
PATH_SUBMIT_TASK = '/api/saas/task/submitTaskDataForSaas'
PATH_UPLOAD = '/api/oss/upload'

HITOKOTO_URL = 'https://v1.hitokoto.cn/'
XYGENG_URL = 'https://api.xygeng.cn/one'
PICS_URL = 'https://picsum.photos/seed/{seed}/640/800'
POLLINATIONS_URL = 'https://image.pollinations.ai/prompt/{prompt}'
PEXELS_SEARCH_URL = 'https://api.pexels.com/v1/search'
POLLINATIONS_PROMPTS = [
    'vertical lifestyle photo, beige knit sweater, blue jeans, white sneakers and canvas tote bag flat lay on cream linen, soft window light, no people, no text, no logo, outfit sharing photo',
    'vertical lifestyle photo, forest green cardigan, white t-shirt, khaki trousers and brown loafers on light wooden floor with a small plant, natural daylight, no people, no text, no logo, outfit sharing photo',
    'vertical lifestyle photo, grey wool coat, black turtleneck, dark jeans and black ankle boots on wooden hanger, minimal warm bedroom, soft daylight, no people, no text, no logo, winter outfit sharing photo',
]

REQUIRED_DEPS = {}
OPTIONAL_DEPS = {}

COMMENT_TEMPLATES = [
    '这套搭配很有层次感，日常参考很实用。',
    '颜色搭配很舒服，简单又有精神，收藏了。',
    '细节处理得很用心，通勤照着穿也不出错。',
    '很喜欢这种干净的风格，耐看又不费力。',
    '版型和配色都很协调，给我不少穿搭灵感。',
    '整体看起来很清爽，适合日常出门参考。',
    '这种简约又有质感的搭配，真的很加分。',
    '从配色到单品选择都很自然，越看越耐看。',
    '日常实穿度很高的一套，已经记下搭配思路。',
    '不张扬但很有品味，氛围感刚刚好。',
]

class ApiError(Exception):
    pass


# ---------------------------------------------------------------------------
# 输出原语
# ---------------------------------------------------------------------------

def say(text=''):
    print(' ' + str(text), flush=True)


def _char_width(ch):
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1


def dwidth(text):
    return sum(_char_width(ch) for ch in str(text))


def cut(text, width):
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


def fit(text, width):
    s = cut(text, width)
    return s + ' ' * max(0, int(width) - dwidth(s))


def section(title):
    """分段标题：▸ 标题（取代横线分隔，手机与电脑显示一致）。"""
    say('▸ ' + str(title))


def sanitize(text, token=None):
    s = str(text or '')
    if token:
        s = s.replace(token, '<TOKEN>')
    s = re.sub(r'(?i)(authorization\s*[:=]\s*)[^\s,;\'"]+', r'\1<TOKEN>', s)
    return s.replace('\r', ' ').replace('\n', ' ')


def mask_account(value):
    """手机号/会员卡号脱敏：11 位以上保留前 3 后 4；更短按实际长度只留首尾。"""
    s = re.sub(r'\s+', '', str(value or ''))
    if len(s) >= 11:
        return s[:3] + '****' + s[-4:]
    if len(s) >= 3:
        return s[0] + '*' * (len(s) - 2) + s[-1]
    if len(s) == 2:
        return s[0] + '*'
    return s or ''


def mask_nickname(value):
    """规范 9.5：昵称/会员名保留首字符，长度 >=3 再保留末字符，中间用 *** 遮盖。"""
    s = str(value or '').strip()
    if len(s) >= 3:
        return s[0] + '***' + s[-1]
    if len(s) == 2:
        return s[0] + '*'
    if len(s) == 1:
        return '*'
    return ''


def split_values(raw):
    raw = (raw or '').strip()
    if not raw:
        return []
    out, seen = [], set()
    for part in re.split(r'[@#&]', raw):
        value = part.strip().strip('"').strip("'")
        if value and value not in seen:
            seen.add(value)
            out.append(value)
    return out


def account_key_for(union_id='', token=''):
    """为本地待审核记录生成稳定的账号键；不把原始 unionId/token 写入状态文件。"""
    raw = str(union_id or token or '').strip()
    prefix = 'u_' if union_id else 't_'
    return prefix + hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def parse_accounts():
    """返回账号列表；有 unionId 时优先走自动换取 token。"""
    unions = split_values(os.getenv('SEMIR_UNION_ID', ''))
    if unions:
        return [{'union_id': u, 'token': ''} for u in unions]
    tokens = split_values(os.getenv('SEMIR_TOKEN', ''))
    return [{'union_id': '', 'token': t} for t in tokens]


def parse_actions(text):
    raw = (text or '').strip()
    if not raw:
        return set(VALID_ACTIONS)
    out = {p.strip().lower() for p in raw.replace('，', ',').split(',') if p.strip()}
    bad = out - VALID_ACTIONS
    if bad:
        raise ValueError('未知动作：{}（可选 like,share,comment,post）'.format(','.join(sorted(bad))))
    return out


# ---------------------------------------------------------------------------
# 通知、自更新、公告（与仓库内其他脚本保持同一约定）
# ---------------------------------------------------------------------------

def notify(title, content):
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


def parse_version(value):
    s = str(value).strip()
    if not re.match(r'^\d+\.\d+\.\d+$', s):
        raise ValueError('非法版本号：{}'.format(s))
    return tuple(int(x) for x in s.split('.'))


def extract_version(text):
    m = VERSION_RE.search(text or '')
    return m.group(1) if m else None


def _cache_bust(url):
    sep = '&' if '?' in url else '?'
    return '{}{}t={}'.format(url, sep, int(time.time() * 1000))


META_FETCH_ATTEMPTS = 2  # version.json / notice.json 这类元数据：重试次数
META_FETCH_TIMEOUT = 3   # 元数据单次超时（秒）；脚本本体下载仍走默认 TIMEOUT
META_FETCH_BUDGET = 5    # 元数据单次抓取的总墙钟预算（秒），各阶段超时不叠加


def fetch_text_url(url, attempts=15, timeout=TIMEOUT, budget=None):
    """轻量文本请求；Range 断点续传，避免半包。"""
    request_url = _cache_bust(url)
    base_headers = {'User-Agent': 'Mozilla/5.0', 'Cache-Control': 'no-cache', 'Accept-Encoding': 'identity'}
    parts, received, expected, last_error = [], 0, None, None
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
                        parts, received = [], 0
                    cl = resp.headers.get('Content-Length')
                    expected = int(cl) if cl and cl.isdigit() else None
                elif status == 206:
                    m = re.match(r'bytes\s+(\d+)-(\d+)/(\d+)', resp.headers.get('Content-Range') or '')
                    if m:
                        start, expected = int(m.group(1)), int(m.group(3))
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
                        chunk, skip = chunk[skip:], 0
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
    say(fit('检查更新：{}'.format(REPO_WEB_URL), WIDTH - 1))
    try:
        remote_registry = json.loads(fetch_text_url(VERSION_URL, attempts=META_FETCH_ATTEMPTS, timeout=META_FETCH_TIMEOUT, budget=META_FETCH_BUDGET))
        if not isinstance(remote_registry, dict):
            raise ValueError('version.json 不是对象')
        node = remote_registry.get(SCRIPT_NAME)
        if not isinstance(node, dict):
            raise ValueError('version.json 缺少脚本节点 {}'.format(SCRIPT_NAME))
        remote_version = str(node.get('version', ''))
        remote_url = node.get('url', '')
        remote_tuple, local_tuple = parse_version(remote_version), parse_version(__version__)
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

    remote_script, downloaded_version = '', None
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

    tmp_path, bak_path, replaced = SCRIPT_PATH + '.tmp', SCRIPT_PATH + '.bak', False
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
    s = str(line).strip()
    if not s:
        return ''
    s = re.sub(r'^#{1,6}\s*', '', s)
    s = re.sub(r'^[-*+]\s+', '· ', s)
    s = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1 (\2)', s)
    return s.replace('**', '').replace('__', '')


def show_notice():
    try:
        obj = json.loads(fetch_text_url(NOTICE_URL, attempts=META_FETCH_ATTEMPTS, timeout=META_FETCH_TIMEOUT, budget=META_FETCH_BUDGET))
        if not isinstance(obj, dict):
            return
        content, version = obj.get('content'), obj.get('version')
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
# HTTP 与账号
# ---------------------------------------------------------------------------

def pick_ua():
    return random.choice(UA_POOL)


def base_headers(token='', content_type='application/json;charset=UTF-8'):
    headers = {
        'user-agent': pick_ua(),
        'xweb_xhr': '1',
        'content-type': content_type,
        'accept': '*/*',
        'sec-fetch-site': 'cross-site',
        'sec-fetch-mode': 'cors',
        'sec-fetch-dest': 'empty',
        'accept-language': 'zh-CN,zh;q=0.9',
        'referer': 'https://servicewechat.com/{}/{}/page-frame.html'.format(APP_ID, MINI_VERSION),
    }
    if token:
        headers['authorization'] = token
    return headers


def http_json(method, url, headers, body=None, timeout=None):
    data = None if body is None else json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers=dict(headers or {}), method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout or TIMEOUT) as resp:
            status, raw = resp.getcode(), resp.read()
    except urllib.error.HTTPError as e:
        status = e.code
        try:
            raw = e.read()
        except Exception:
            raw = b''
    except Exception as e:
        return 0, None, friendly_error(e)
    text = raw.decode('utf-8', 'replace')
    try:
        parsed = json.loads(text)
    except Exception:
        parsed = None
    return status, parsed, text


def login_by_union(union_id):
    """plugAuth 只需 unionId + mpAppId；源码未使用 wx.login 的 code。"""
    body = {'unionId': union_id, 'mpAppId': APP_ID}
    status, parsed, text = http_json('POST', API_BASE + PATH_LOGIN, base_headers(), body)
    if status == 0:
        raise ApiError('网络异常：{}'.format(cut(sanitize(text), 120)))
    if status != 200 or not isinstance(parsed, dict):
        raise ApiError('登录 HTTP {}：{}'.format(status, cut(sanitize(text), 100)))
    if parsed.get('code') != 0 or not isinstance(parsed.get('data'), dict):
        raise ApiError('登录失败 code={}：{}'.format(parsed.get('code'), parsed.get('message') or '未知错误'))
    data = parsed['data']
    token = str(data.get('token') or '').strip()
    if len(token) < 16:
        raise ApiError('登录返回缺少有效 token')
    return {
        'token': token,
        'member_id': int(data.get('memberId') or 0),
        'nickname': str(data.get('nickname') or ''),
        'card_number': str(data.get('cardNumber') or ''),
        'is_member': str(data.get('isMember') or ''),
    }


class SemirClient:
    def __init__(self, token, member_id=0, nickname='', union_id='', card_number=''):
        self.token = str(token or '').strip()
        self.member_id = int(member_id or 0)
        self.nickname = str(nickname or '')
        self.union_id = union_id
        self.card_number = str(card_number or '')
        self.account_key = account_key_for(union_id, self.token)

    def _api(self, path, method='GET', body=None, query=None, auth=True):
        url = API_BASE + path
        if query:
            url += '?' + urllib.parse.urlencode(query)
        status, parsed, text = http_json(method, url, base_headers(self.token if auth else ''), body)
        if status == 0:
            raise ApiError('网络异常：{}'.format(cut(sanitize(text, self.token), 120)))
        if status != 200:
            raise ApiError('HTTP {}：{}'.format(status, cut(sanitize(text.replace('\n', ' '), self.token), 100)))
        if not isinstance(parsed, dict):
            raise ApiError('返回非 JSON 对象：{}'.format(cut(sanitize(text, self.token), 100)))
        code = parsed.get('code')
        if code != 0:
            msg = parsed.get('message') or parsed.get('msg') or '未知错误'
            raise ApiError('业务码 {}：{}'.format(code, sanitize(msg, self.token)))
        return parsed.get('data')

    def load_profile(self):
        data = self._api(PATH_MEMBER_DETAIL)
        if not isinstance(data, dict):
            raise ApiError('会员信息 data 异常')
        self.member_id = int(data.get('memberId') or data.get('id') or 0)
        self.nickname = str(data.get('nickname') or data.get('fullName') or '')
        self.card_number = str(data.get('cardNumber') or '')
        if not self.member_id:
            raise ApiError('会员信息缺少 memberId')
        return data

    def get_tasks(self):
        data = self._api(PATH_TASK_LIST)
        if not isinstance(data, list):
            raise ApiError('任务列表 data 异常')
        return data

    def get_coin(self):
        data = self._api(PATH_COIN)
        if not isinstance(data, dict):
            return 0
        try:
            return int(data.get('coinAmount') or 0)
        except (TypeError, ValueError):
            return 0

    def get_member_points(self):
        """会员中心总积分（与任务页社区积分不同）。"""
        data = self._api('/api/saas/memberData/searchPoint')
        try:
            return int(data or 0)
        except (TypeError, ValueError):
            return 0

    def get_feed(self, page_num=1, page_size=30):
        data = self._api(PATH_FEED, query={'pageNum': page_num, 'pageSize': page_size})
        if not isinstance(data, dict):
            raise ApiError('社区列表 data 异常')
        return data.get('records') or []

    def get_my_posts(self, page_size=50):
        data = self._api(PATH_MY_POSTS, query={
            'pageNum': 1, 'pageSize': page_size, 'memberId': self.member_id, 'status': 'FORMAL'})
        if not isinstance(data, dict):
            return []
        return data.get('records') or []

    def like_post(self, outfit_id):
        data = self._api(PATH_LIKE, 'POST', {
            'sourceId': int(outfit_id), 'isCancel': False, 'type': 'UPVOTE_OUTFIT'})
        try:
            return int(data or 0)
        except (TypeError, ValueError):
            return 0

    def share_outfit(self, outfit_id):
        body = [{
            'taskCode': 'SHARE',
            'memberId': self.member_id,
            'operateTime': int(time.time() * 1000),
            'type': 'USUAL_TASK',
            'outfitId': int(outfit_id),
        }]
        data = self._api(PATH_SUBMIT_TASK, 'POST', body)
        return data if isinstance(data, list) else []

    def comment_post(self, outfit_id, text):
        return self._api(PATH_COMMENT_ADD, 'POST', {
            'comment': text, 'outfitId': int(outfit_id), 'type': 'COMMENT'})

    def upload_image(self, file_path):
        path = os.path.abspath(file_path)
        if not os.path.isfile(path):
            raise ApiError('图片不存在：{}'.format(path))
        size = os.path.getsize(path)
        if size <= 0 or size > 5 * 1024 * 1024:
            raise ApiError('图片大小需在 1B-5MB 之间：{}'.format(os.path.basename(path)))
        ext = os.path.splitext(path)[1].lower()
        if ext not in ('.jpg', '.jpeg', '.png', '.webp'):
            raise ApiError('不支持的图片格式：{}'.format(ext))
        mime = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}[ext]
        boundary = '----WebKitFormBoundary' + uuid.uuid4().hex[:16]
        parts = []
        def field(name, value):
            parts.append(('--{}\r\nContent-Disposition: form-data; name="{}"\r\n\r\n{}\r\n'.format(
                boundary, name, value)).encode('utf-8'))
        field('path', 'ootd/{}/'.format(self.member_id))
        with open(path, 'rb') as f:
            content = f.read()
        parts.append(('--{}\r\nContent-Disposition: form-data; name="file"; filename="{}"\r\n'
                      'Content-Type: {}\r\n\r\n').format(boundary, os.path.basename(path), mime).encode('utf-8'))
        parts.append(content)
        parts.append(('\r\n--{}--\r\n'.format(boundary)).encode('utf-8'))
        body = b''.join(parts)
        headers = base_headers(self.token, 'multipart/form-data; boundary={}'.format(boundary))
        headers['accept'] = 'application/json;charset=UTF-8'
        req = urllib.request.Request(API_BASE + PATH_UPLOAD, data=body, headers=headers, method='POST')
        try:
            with urllib.request.urlopen(req, timeout=max(TIMEOUT, 40)) as resp:
                status, raw = resp.getcode(), resp.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        except Exception as e:
            raise ApiError('上传网络异常：{}'.format(e))
        text = raw.decode('utf-8', 'replace')
        try:
            parsed = json.loads(text)
        except Exception:
            raise ApiError('上传返回非 JSON（HTTP {}）'.format(status))
        if status != 200 or parsed.get('code') != 0:
            raise ApiError('上传失败 HTTP {} code={}：{}'.format(status, parsed.get('code'), parsed.get('message') or ''))
        url = parsed.get('data')
        if not isinstance(url, str) or not url.startswith(('http://', 'https://')):
            raise ApiError('上传返回缺少图片地址')
        return url

    def publish_post(self, title, content, image_url):
        payload = build_outfit_payload(title, content, image_url)
        data = self._api(PATH_OUTFIT_SAVE, 'POST', payload)
        if not isinstance(data, dict):
            raise ApiError('发帖返回 data 异常')
        return data


# ---------------------------------------------------------------------------
# 纯函数：任务规划、文案、状态
# ---------------------------------------------------------------------------

def _task_map(tasks):
    out = {}
    for t in tasks or []:
        if isinstance(t, dict) and t.get('taskCode'):
            out[str(t['taskCode'])] = t
    return out


def _as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def task_remaining(task, default_limit=0):
    if not isinstance(task, dict):
        return max(0, int(default_limit))
    status = str(task.get('status') or '').upper()
    if status == 'FINISHED':
        return 0
    limit = _as_int(task.get('limitPerDay'), default_limit)
    done = _as_int(task.get('finishCount'), 0)
    return max(0, limit - done)


def comment_quota(task, pending_submitted, cap=5, run_max=None):
    """审核中的评论也占用当日额度；次数取服务端 limitPerDay - 已完成，run_max 只是可选上限。"""
    if not isinstance(task, dict):
        return 0
    if str(task.get('status') or '').upper() == 'FINISHED':
        return 0
    limit = _as_int(task.get('limitPerDay'), 0)
    if limit <= 0:
        limit = int(cap)
    done = max(_as_int(task.get('finishCount'), 0), _as_int(pending_submitted, 0))
    remain = max(0, limit - done)
    if run_max is not None:
        remain = min(remain, int(run_max))
    return remain


def plan_posts(post_task, first_task, submitted_today, post_max=None):
    """结合每日发帖任务和首次发帖任务，算本次还能发几篇；post_max 为 None 时按服务端 limitPerDay。"""
    if not isinstance(post_task, dict):
        return 0
    limit = _as_int(post_task.get('limitPerDay'), 0)
    if str(post_task.get('status') or '').upper() == 'FINISHED':
        remaining = 0
    else:
        done = max(_as_int(post_task.get('finishCount'), 0), _as_int(submitted_today, 0))
        remaining = max(0, limit - done)
    first_need = isinstance(first_task, dict) and task_remaining(first_task, 1) > 0 and _as_int(submitted_today) == 0
    desired = max(remaining, 1 if first_need else 0)
    cap = limit if post_max is None else min(int(post_max), limit)
    return max(0, min(desired, cap))


ONLINE_UA = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36'
)
ONLINE_UA_POOL = [
    ONLINE_UA,
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 '
    '(KHTML, like Gecko) Version/17.6 Safari/605.1.15',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:139.0) Gecko/20100101 Firefox/139.0',
]


def online_get(url, headers=None, timeout=None, tries=3):
    """GET 在线内容接口；失败重试，不读取本地文件。"""
    last = None
    req_headers = {'User-Agent': random.choice(ONLINE_UA_POOL), 'Accept': 'application/json,text/plain,*/*'}
    if headers:
        req_headers.update(headers)
    for attempt in range(max(1, int(tries))):
        try:
            req = urllib.request.Request(url, headers=req_headers)
            with urllib.request.urlopen(req, timeout=timeout or max(TIMEOUT, 30)) as resp:
                if resp.getcode() != 200:
                    raise ApiError('HTTP {}'.format(resp.getcode()))
                data = resp.read()
                if not data:
                    raise ApiError('空响应')
                return data
        except Exception as e:
            last = e
            if attempt + 1 < max(1, int(tries)):
                time.sleep(0.8 * (attempt + 1))
    raise ApiError('在线接口请求失败：{}'.format(cut(sanitize(str(last)), 120)))


def parse_hitokoto(obj):
    if not isinstance(obj, dict):
        raise ApiError('Hitokoto 返回非对象')
    quote = re.sub(r'\s+', ' ', str(obj.get('hitokoto') or '')).strip()
    if len(quote) < 3:
        raise ApiError('Hitokoto 返回内容为空')
    source = re.sub(r'\s+', ' ', str(obj.get('from_who') or obj.get('from') or '一言')).strip()
    return {'quote': quote, 'source': source[:20], 'api': 'hitokoto'}


def parse_xygeng(obj):
    if not isinstance(obj, dict) or _as_int(obj.get('code')) != 200:
        raise ApiError('XYGENG 返回异常')
    data = obj.get('data') if isinstance(obj.get('data'), dict) else {}
    quote = re.sub(r'\s+', ' ', str(data.get('content') or '')).strip()
    if len(quote) < 3:
        raise ApiError('XYGENG 返回内容为空')
    source = re.sub(r'\s+', ' ', str(data.get('origin') or data.get('name') or '一句')).strip()
    return {'quote': quote, 'source': source[:20], 'api': 'xygeng'}


def fetch_hitokoto(timeout=None):
    query = urllib.parse.urlencode({
        'encode': 'json', 'c': ['d', 'i'], '_': int(time.time() * 1000),
    }, doseq=True)
    raw = online_get(HITOKOTO_URL + '?' + query, timeout=timeout, tries=3)
    try:
        obj = json.loads(raw.decode('utf-8', 'replace'))
    except Exception:
        raise ApiError('Hitokoto 返回非 JSON')
    return parse_hitokoto(obj)


def fetch_xygeng(timeout=None):
    raw = online_get(XYGENG_URL + '?_=' + str(int(time.time() * 1000)), timeout=timeout, tries=3)
    try:
        obj = json.loads(raw.decode('utf-8', 'replace'))
    except Exception:
        raise ApiError('XYGENG 返回非 JSON')
    return parse_xygeng(obj)


def fetch_online_quote(preferred=None, timeout=None):
    """从在线文案接口取一句；主接口失败自动切换另一个，不使用本地文案库。"""
    order = []
    for name in (preferred or TEXT_API, 'hitokoto', 'xygeng'):
        name = str(name or '').strip().lower()
        if name in ('hitokoto', 'xygeng') and name not in order:
            order.append(name)
    failures = []
    for name in order:
        try:
            return fetch_hitokoto(timeout=timeout) if name == 'hitokoto' else fetch_xygeng(timeout=timeout)
        except Exception as e:
            failures.append('{}: {}'.format(name, cut(friendly_error(e), 80)))
    raise ApiError('在线文案接口均不可用：{}'.format('；'.join(failures) or '未配置'))


def build_online_copy(info, day_ordinal, submitted, slot):
    """把在线取到的句子转成标题与正文；标题后缀带日期序号，正文保留原句与出处。"""
    quote = re.sub(r'\s+', ' ', str((info or {}).get('quote') or '')).strip().strip('“”"')
    if len(quote) < 3:
        raise ValueError('在线文案为空')
    core = re.sub(r'[\s\u3000，。！？、；：,.!?;:"“”‘’（）()《》〈〉—\-…]+', '', quote)[:12] or '今日随笔'
    title = '{}·{:03d}{}'.format(core, int(day_ordinal) % 1000, int(slot) + 1)[:20]
    source = re.sub(r'\s+', ' ', str((info or {}).get('source') or '')).strip()[:20]
    content = '“{}”'.format(quote)
    if source:
        content += '——{}'.format(source)
    content += '。今天把这句话记在日常穿搭里，分享给同样喜欢记录生活的朋友。'
    return title, content


def build_online_image_url(day_ordinal, submitted, slot, image_api=None, timeout=None):
    """按配置返回在线图片 URL；picsum 无需密钥，pollinations 生成穿搭图，pexels 需可选 Key。"""
    api = str(image_api or IMAGE_API).strip().lower()
    seed = 'semir-{}-{}-{}'.format(day_ordinal, submitted, int(slot) + 1)
    if api == 'picsum':
        return PICS_URL.format(seed=urllib.parse.quote(seed, safe=''))
    if api == 'pollinations':
        prompt = POLLINATIONS_PROMPT or POLLINATIONS_PROMPTS[(int(day_ordinal) + int(submitted) + int(slot)) % len(POLLINATIONS_PROMPTS)]
        seed_num = (int(day_ordinal) * 97 + int(submitted) * 31 + int(slot) * 7 + 1) % 2147483647
        query = urllib.parse.urlencode({'width': 640, 'height': 800, 'seed': seed_num, 'safe': 'true', 'nologo': 'true'})
        return POLLINATIONS_URL.format(prompt=urllib.parse.quote(prompt, safe='')) + '?' + query
    if api == 'pexels':
        if not PEXELS_API_KEY:
            raise ApiError('SEMIR_IMAGE_API=pexels 需要配置 SEMIR_PEXELS_API_KEY')
        page = 1 + ((int(day_ordinal) + int(submitted) + int(slot)) % 5)
        query = urllib.parse.urlencode({'query': IMAGE_QUERY, 'per_page': 15, 'page': page, 'orientation': 'portrait'})
        raw = online_get(PEXELS_SEARCH_URL + '?' + query, headers={'Authorization': PEXELS_API_KEY}, timeout=timeout, tries=2)
        try:
            obj = json.loads(raw.decode('utf-8', 'replace'))
        except Exception:
            raise ApiError('Pexels 返回非 JSON')
        photos = obj.get('photos') if isinstance(obj, dict) else None
        if not isinstance(photos, list) or not photos:
            raise ApiError('Pexels 没有搜到图片')
        photo = photos[(int(day_ordinal) + int(submitted) + int(slot)) % len(photos)]
        src = photo.get('src') if isinstance(photo, dict) else {}
        url = (src or {}).get('portrait') or (src or {}).get('large2x') or (src or {}).get('large')
        if not isinstance(url, str) or not url.startswith(('http://', 'https://')):
            raise ApiError('Pexels 返回缺少图片地址')
        return url
    raise ApiError('未知 SEMIR_IMAGE_API：{}（可选 picsum、pollinations、pexels）'.format(api))


def build_outfit_payload(title, content, image_url):
    """与发布页 addOutfit 提交的 dataForm 对齐；不填话题、不关联商品。"""
    return {
        'typeName': '',
        'subject': '',
        'eventNo': '',
        'dressList': [],
        'subjectList': [],
        'toMember': [],
        'status': 'FORMAL',
        'title': str(title)[:20],
        'content': str(content),
        'images': [image_url],
        'coverImg': image_url,
        'outfitStyleIds': [],
        'goodCodeDTO': {},
    }


def build_comment_text(record, index):
    title = re.sub(r'\s+', ' ', str((record or {}).get('title') or '今日穿搭')).strip()
    title = title.strip('「」')[:16] or '今日穿搭'
    template = COMMENT_TEMPLATES[int(index) % len(COMMENT_TEMPLATES)]
    return '「{}」{}'.format(title, template)


def count_posts_today(records, today):
    n = 0
    for r in records or []:
        if isinstance(r, dict) and str(r.get('createDate') or '')[:10] == today:
            n += 1
    return n


def today_cst():
    return datetime.now(CST).strftime('%Y-%m-%d')


def _blank_state():
    return {'version': 2, 'accounts': {}}


def load_state(path=None):
    path = path or STATE_PATH
    try:
        with open(path, 'r', encoding='utf-8') as f:
            obj = json.load(f)
        if not isinstance(obj, dict):
            return _blank_state()
        obj['version'] = 2
        accounts = obj.get('accounts') if isinstance(obj.get('accounts'), dict) else {}
        cutoff = (datetime.now(CST).date() - timedelta(days=3)).strftime('%Y-%m-%d')
        def prune(days):
            return {k: v for k, v in (days or {}).items() if isinstance(k, str) and k >= cutoff and isinstance(v, dict)}
        clean_accounts = {}
        for key, acct in accounts.items():
            if isinstance(acct, dict):
                acct['days'] = prune(acct.get('days'))
                clean_accounts[key] = acct
        obj['accounts'] = clean_accounts
        if isinstance(obj.get('days'), dict):
            # v1 旧状态：保留在顶层，由首个账号通过 get_account_state 迁移，避免丢失当日待审核记录。
            obj['days'] = prune(obj['days'])
        else:
            obj.pop('days', None)
        return obj
    except Exception:
        return _blank_state()


def get_account_state(state, account_key):
    """取某账号独立的 days 状态；首次访问时把 v1 顶层 days 迁移给该账号。"""
    accounts = state.setdefault('accounts', {})
    acct = accounts.setdefault(str(account_key or 'default'), {})
    acct.setdefault('days', {})
    legacy = state.pop('days', None)
    if isinstance(legacy, dict) and legacy:
        for day, bucket in legacy.items():
            if not isinstance(bucket, dict):
                continue
            target = acct['days'].setdefault(day, {})
            for kind in ('comments', 'posts'):
                old = target.get(kind) if isinstance(target.get(kind), list) else []
                add = bucket.get(kind) if isinstance(bucket.get(kind), list) else []
                seen = {json.dumps(x, sort_keys=True, ensure_ascii=False, default=str) for x in old}
                for item in add:
                    sig = json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)
                    if sig not in seen:
                        old.append(item)
                        seen.add(sig)
                target[kind] = old
    return acct


def save_state(state, path=None):
    path = path or STATE_PATH
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(state, f, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, path)


def _day_bucket(state, today):
    days = state.setdefault('days', {})
    bucket = days.setdefault(today, {})
    bucket.setdefault('comments', [])
    bucket.setdefault('posts', [])
    return bucket


def count_state_today(state, today, kind):
    bucket = (state.get('days') or {}).get(today) or {}
    items = bucket.get(kind) or []
    return len(items) if isinstance(items, list) else 0


def rotated(seq, start):
    if not seq:
        return []
    k = int(start) % len(seq)
    return seq[k:] + seq[:k]


def list_media_files(directory):
    if not os.path.isdir(directory):
        return []
    exts = ('.jpg', '.jpeg', '.png', '.webp')
    out = []
    for name in sorted(os.listdir(directory)):
        p = os.path.join(directory, name)
        if os.path.isfile(p) and name.lower().endswith(exts):
            out.append(p)
    return out


def polite_sleep(low, high):
    lo, hi = max(0.0, float(low)), max(0.0, float(high))
    if hi > 0:
        time.sleep(random.uniform(min(lo, hi), max(lo, hi)))


# ---------------------------------------------------------------------------
# 业务执行
# ---------------------------------------------------------------------------

def task_brief(tasks):
    m = _task_map(tasks)
    names = (('FIRST_POST', '首次发帖'), ('POST', '每日发帖'), ('COMMENTS', '每日评论'),
             ('SHARE', '帖子分享'), ('LIKE', '帖子点赞'))
    parts = []
    for code, label in names:
        t = m.get(code) or {}
        parts.append('{} {}/{}'.format(label, _as_int(t.get('finishCount')), _as_int(t.get('limitPerDay'))))
    return '｜'.join(parts)


def _fetch_feed_pool(api, page_count=2):
    pool, seen = [], set()
    for page in range(1, page_count + 1):
        for rec in api.get_feed(page, 30) or []:
            if not isinstance(rec, dict):
                continue
            rid = _as_int(rec.get('id'), 0)
            if rid <= 0 or rid in seen:
                continue
            if api.nickname and rec.get('nickname') == api.nickname:
                continue
            seen.add(rid)
            pool.append(rec)
    return pool


def _err_text(e, token=None):
    return cut(sanitize(friendly_error(e), token), max(40, WIDTH - 8))


def run_account(api, index, opts, state):
    label = '账号{}'.format(index)
    today = today_cst()
    day_ordinal = datetime.strptime(today, '%Y-%m-%d').date().toordinal()
    acct_state = get_account_state(state, getattr(api, 'account_key', 'default'))
    before_tasks, before_coin = api.get_tasks(), api.get_coin()
    before_points = 0
    try:
        before_points = api.get_member_points()
    except Exception:
        pass
    say('')
    name = api.nickname or ''
    account = mask_nickname(name) or mask_account(api.card_number or api.member_id) or '({})'.format(index)
    say('▸ {} {}，积分:{}'.format(label, account, before_points))
    say('任务前 {}'.format(task_brief(before_tasks)))
    result = {
        'ok': True, 'label': label, 'account': account, 'member_id': api.member_id,
        'before_points': before_points, 'after_points': before_points,
        'before_coin': before_coin, 'after_coin': before_coin,
        'before_tasks': before_tasks, 'after_tasks': before_tasks, 'actions': {}, 'errors': [],
    }
    actions = set(opts['actions'])
    errors = result['errors']
    feed = []

    if actions & {'like', 'share', 'comment'}:
        try:
            feed = _fetch_feed_pool(api, 2)
        except Exception as e:
            errors.append('社区列表：{}'.format(_err_text(e, api.token)))
            say('✗ 社区列表读取失败：{}'.format(_err_text(e, api.token)))

    # ---- 点赞 ----
    if 'like' in actions:
        try:
            tasks_now = api.get_tasks()
            want = task_remaining(_task_map(tasks_now).get('LIKE'), 5)
            candidates = rotated([r for r in feed if not r.get('isUpvoted') and _as_int(r.get('id')) > 0], day_ordinal)
            if want <= 0:
                say('▶ 点赞：今日已完成，无需操作')
                result['actions']['like'] = {'done': 0, 'reward': 0, 'planned': 0}
            elif not candidates:
                raise ApiError('没有找到未点赞的帖子')
            else:
                done, reward, errs = 0, 0, 0
                for rec in candidates:
                    if done >= want:
                        break
                    try:
                        reward += api.like_post(rec['id'])
                        done += 1
                    except Exception as e:
                        errs += 1
                        errors.append('点赞：{}'.format(_err_text(e, api.token)))
                    polite_sleep(opts['delay_min'], opts['delay_max'])
                line = '▶ 点赞：成功 {} 次（任务奖励 +{}）'.format(done, reward)
                if errs:
                    line += '，失败 {} 次'.format(errs)
                say(line)
                result['actions']['like'] = {'done': done, 'reward': reward, 'planned': want, 'failed': errs}
        except Exception as e:
            errors.append('点赞：{}'.format(_err_text(e, api.token)))
            say('✗ 点赞失败：{}'.format(_err_text(e, api.token)))

    # ---- 分享 ----
    if 'share' in actions:
        try:
            tasks_now = api.get_tasks()
            want = task_remaining(_task_map(tasks_now).get('SHARE'), 5)
            pool = rotated([r for r in feed if _as_int(r.get('id')) > 0], day_ordinal * 5)
            if want <= 0:
                say('▶ 分享：今日已完成，无需操作')
                result['actions']['share'] = {'done': 0, 'reward': 0, 'planned': 0}
            elif not pool:
                raise ApiError('没有可分享的帖子')
            else:
                done, reward, errs = 0, 0, 0
                for rec in pool:
                    if done >= want:
                        break
                    try:
                        items = api.share_outfit(rec['id'])
                        reward += sum(_as_int(x.get('amount'), 0) for x in items if isinstance(x, dict))
                        done += 1
                    except Exception as e:
                        errs += 1
                        errors.append('分享：{}'.format(_err_text(e, api.token)))
                    polite_sleep(opts['delay_min'], opts['delay_max'])
                line = '▶ 分享：成功 {} 次（任务奖励 +{}）'.format(done, reward)
                if errs:
                    line += '，失败 {} 次'.format(errs)
                say(line)
                result['actions']['share'] = {'done': done, 'reward': reward, 'planned': want, 'failed': errs}
        except Exception as e:
            errors.append('分享：{}'.format(_err_text(e, api.token)))
            say('✗ 分享失败：{}'.format(_err_text(e, api.token)))

    # ---- 评论 ----
    if 'comment' in actions:
        try:
            tasks_now = api.get_tasks()
            pending = count_state_today(acct_state, today, 'comments')
            want = min(comment_quota(_task_map(tasks_now).get('COMMENTS'), pending, 5, opts['comment_max']), len(feed))
            if want <= 0:
                say('▶ 评论：今日已提交或已获积分 {} 条，无需再发'.format(max(pending, _as_int((_task_map(tasks_now).get('COMMENTS') or {}).get('finishCount')))))
                result['actions']['comment'] = {'done': 0, 'planned': 0}
            else:
                done, errs = 0, 0
                bucket = _day_bucket(acct_state, today)
                consumed = max(pending, _as_int((_task_map(tasks_now).get('COMMENTS') or {}).get('finishCount')))
                for slot in range(want):
                    rec = feed[(day_ordinal * 5 + consumed + slot) % len(feed)]
                    text = build_comment_text(rec, day_ordinal * 5 + consumed + slot)
                    try:
                        cid = api.comment_post(rec['id'], text)
                        bucket['comments'].append({
                            'id': cid, 'outfitId': _as_int(rec.get('id')), 'text': text,
                            'time': int(time.time()), 'audit': 'PENDING',
                        })
                        done += 1
                        save_state(state, opts['state_path'])
                    except Exception as e:
                        errs += 1
                        errors.append('评论：{}'.format(_err_text(e, api.token)))
                    polite_sleep(opts['delay_min'], opts['delay_max'])
                total_today = count_state_today(acct_state, today, 'comments')
                line = '▶ 评论：提交 {} 条，审核通过后积分到账（今日已提交 {}/5）'.format(done, total_today)
                if errs:
                    line += '，失败 {} 次'.format(errs)
                say(line)
                result['actions']['comment'] = {'done': done, 'planned': want, 'failed': errs}
        except Exception as e:
            errors.append('评论：{}'.format(_err_text(e, api.token)))
            say('✗ 评论失败：{}'.format(_err_text(e, api.token)))

    # ---- 发帖 ----
    if 'post' in actions:
        try:
            tasks_now = api.get_tasks()
            tm = _task_map(tasks_now)
            post_task, first_task = tm.get('POST'), tm.get('FIRST_POST')
            state_posts = count_state_today(acct_state, today, 'posts')
            try:
                api_today_posts = count_posts_today(api.get_my_posts(), today)
            except Exception:
                api_today_posts = None
            done_pts = _as_int((post_task or {}).get('finishCount'))
            # 以服务端今日正式帖为准（含待审核）；只有该只读接口失败时才退回本地状态。
            submitted = max(done_pts, api_today_posts if api_today_posts is not None else state_posts)
            want = plan_posts(post_task, first_task, submitted, opts['post_max'])
            local_files = list_media_files(opts.get('media_dir', '')) if opts.get('media_dir') else []
            if want <= 0:
                say('▶ 发帖：今日已提交或已获积分 {} 篇，无需再发'.format(submitted))
                result['actions']['post'] = {'done': 0, 'planned': 0}
            else:
                done, errs = 0, 0
                bucket = _day_bucket(acct_state, today)
                copy_sources, image_sources = set(), set()
                for slot in range(want):
                    try:
                        quote = fetch_online_quote(opts.get('text_api'))
                        title, content = build_online_copy(quote, day_ordinal, submitted, slot)
                        if local_files:
                            image_path = local_files[(day_ordinal + submitted + slot) % len(local_files)]
                            image_url = api.upload_image(image_path)
                            image_source = 'local:' + os.path.basename(image_path)
                        else:
                            image_url = build_online_image_url(day_ordinal, submitted, slot, opts.get('image_api'))
                            image_source = str(opts.get('image_api') or IMAGE_API)
                        saved = api.publish_post(title, content, image_url)
                        bucket['posts'].append({
                            'id': saved.get('id'), 'title': title, 'content': content,
                            'image_url': image_url, 'image_source': image_source,
                            'copy_source': quote.get('api', ''), 'quote': quote.get('quote', ''),
                            'source': quote.get('source', ''), 'time': int(time.time()), 'audit': 'PENDING',
                        })
                        done += 1
                        copy_sources.add(str(quote.get('api') or ''))
                        image_sources.add(image_source.split(':', 1)[0])
                        save_state(state, opts['state_path'])
                    except Exception as e:
                        errs += 1
                        errors.append('发帖：{}'.format(_err_text(e, api.token)))
                        # 在线文案/图片接口失败时换下一个时间槽重试；森马写接口失败则停止，避免重复提交
                        if '在线' in str(e) or 'Pexels' in str(e) or '上传' in str(e):
                            continue
                        break
                    polite_sleep(opts['delay_min'], opts['delay_max'])
                source = '文案 {} / 图片 {}'.format(
                    ','.join(sorted(x for x in copy_sources if x)) or opts.get('text_api') or TEXT_API,
                    ','.join(sorted(image_sources)) or opts.get('image_api') or IMAGE_API)
                line = '▶ 发帖：发布 {} 篇（{}），审核通过后积分到账（今日已提交 {}/3）'.format(
                    done, source, min(3, submitted + done))
                if errs:
                    line += '，失败 {} 次'.format(errs)
                say(line)
                result['actions']['post'] = {'done': done, 'planned': want, 'failed': errs}
        except Exception as e:
            errors.append('发帖：{}'.format(_err_text(e, api.token)))
            say('✗ 发帖失败：{}'.format(_err_text(e, api.token)))

    after_tasks, after_coin = api.get_tasks(), api.get_coin()
    try:
        after_points = api.get_member_points()
    except Exception:
        after_points = before_points
    result.update({'after_tasks': after_tasks, 'after_coin': after_coin, 'after_points': after_points})
    say('任务后 积分:{}｜{}'.format(after_points, task_brief(after_tasks)))
    pending_comments = count_state_today(acct_state, today, 'comments')
    pending_posts = count_state_today(acct_state, today, 'posts')
    if pending_comments or pending_posts:
        say('待审核记录：评论 {} 条、发帖 {} 篇；通过后积分会自动到账，重复运行不会超出每日上限。'.format(
            pending_comments, pending_posts))
    if errors:
        say('本次有 {} 个失败/警告项：{}'.format(len(errors), errors[0]))
        result['ok'] = False
    return result


def print_summary(results, elapsed):
    say('▸ 执行汇总（用时 {:.1f} 秒）'.format(elapsed))
    good = bad = 0
    for r in results:
        if r.get('ok'):
            good += 1
        else:
            bad += 1
        say('{} {}：积分 {} → {}｜{}'.format(
            r.get('label', '账号'), r.get('account', '未知账号'),
            r.get('before_points', 0), r.get('after_points', 0),
            cut(task_brief(r.get('after_tasks')), max(20, WIDTH - 3))))
        for err in (r.get('errors') or [])[:2]:
            say('   ! ' + cut(err, max(10, WIDTH - 6)))
    say('成功 {} 个，失败 {} 个'.format(good, bad))
    return good, bad


def main():
    args = sys.argv[1:]
    if '--update' in args or '-u' in args:
        return check_update(write=True, force='--force' in args)
    if '--check' in args:
        return check_update(write=False)

    if '--no-update' not in args and str(os.getenv('SEMIR_SKIP_UPDATE', '')).strip() != '1':
        check_update(write=True)   # 失败不阻塞
    show_notice()                  # 失败静默

    accounts = parse_accounts()
    if not accounts:
        say('✗ 未配置环境变量 SEMIR_UNION_ID 或 SEMIR_TOKEN')
        return 1

    try:
        action_text = os.getenv('SEMIR_ACTIONS', '')
        for i, a in enumerate(args):
            if a == '--only' and i + 1 < len(args):
                action_text = args[i + 1]
            elif a.startswith('--only='):
                action_text = a.split('=', 1)[1]
        actions = parse_actions(action_text)
    except ValueError as e:
        say('✗ ' + friendly_error(e))
        return 1

    post_max = POST_MAX
    comment_max = COMMENT_MAX
    for i, a in enumerate(args):
        try:
            if a == '--post-max' and i + 1 < len(args):
                post_max = max(0, min(50, int(args[i + 1])))
            elif a.startswith('--post-max='):
                post_max = max(0, min(50, int(a.split('=', 1)[1])))
            elif a == '--comment-max' and i + 1 < len(args):
                comment_max = max(0, min(50, int(args[i + 1])))
            elif a.startswith('--comment-max='):
                comment_max = max(0, min(50, int(a.split('=', 1)[1])))
        except ValueError:
            pass

    opts = {
        'actions': actions, 'post_max': post_max, 'comment_max': comment_max,
        'state_path': STATE_PATH, 'media_dir': MEDIA_DIR_OVERRIDE,
        'text_api': TEXT_API, 'image_api': IMAGE_API,
        'delay_min': DELAY_MIN, 'delay_max': DELAY_MAX,
    }
    state = load_state(STATE_PATH)
    started = time.time()
    results = []
    say('森马会员社区任务 v{}'.format(__version__))
    for idx, acc in enumerate(accounts, start=1):
        try:
            if acc['union_id']:
                login = login_by_union(acc['union_id'])
                api = SemirClient(login['token'], login['member_id'], login['nickname'], acc['union_id'],
                                  login.get('card_number', ''))
            else:
                api = SemirClient(acc['token'])
                api.load_profile()
            results.append(run_account(api, idx, opts, state))
        except Exception as e:
            results.append({
                'ok': False, 'label': '账号{}'.format(idx), 'account': '未知账号', 'member_id': 0,
                'before_points': 0, 'after_points': 0, 'before_coin': 0, 'after_coin': 0,
                'before_tasks': [], 'after_tasks': [],
                'errors': [_err_text(e, acc.get('token'))],
            })
        if idx < len(accounts):
            polite_sleep(DELAY_MIN, DELAY_MAX)

    try:
        save_state(state, STATE_PATH)
    except Exception as e:
        say('✗ 状态保存失败：{}'.format(_err_text(e)))

    elapsed = time.time() - started
    ok_count, bad_count = print_summary(results, elapsed)
    lines = ['成功 {} 个，失败 {} 个，用时 {:.1f} 秒'.format(ok_count, bad_count, elapsed)]
    for r in results:
        if not r.get('ok'):
            lines.append('{}：{}'.format(r.get('label', '账号'), (r.get('errors') or ['执行失败'])[0]))
    notify('森马会员社区任务', '\n'.join(lines))
    return 0 if bad_count == 0 else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say('… 已手动中断')
        sys.exit(130)
