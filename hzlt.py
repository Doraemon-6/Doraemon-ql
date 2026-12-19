"""
洪泽论坛 · 每日签到 + 点赞 + 分享 + 领取任务奖励


抓取: 打开「洪泽论坛」APP → 抓包 myCenter 接口 → 获取 Cookie(即 token)
环境变量名:hzlt_data
多账号支持: JSON 数组, 或 token 用 & 或换行分割

`hzlt_data`    `[{"token":"xxx","userName":"账号1"}]` 或 `token1&token2` 或 `token1#备注1&token2#备注2`    ✅ (必填)
`hzlt_task_signin`    `false`    ❌ (不写默认开, 每日签到)
`hzlt_task_applaud`    `false`    ❌ (不写默认开, 每日点赞)
`hzlt_task_share`    `false`    ❌ (不写默认开, 分享任务5次)
`hzlt_task_reward`    `false`    ❌ (不写默认开, 领取分享任务奖励)
`hzlt_debug`    `true`    ❌ (不写默认关, 调试日志)

依赖: pip install requests
"""

import os
import sys
import json
import random
import time
import re
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Optional

# 设置标准输出为 UTF-8 编码
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

try:
    import requests
except ImportError:
    safe_print("[ERROR] 缺少 requests, 请先执行: pip install requests")
    sys.exit(1)


# ==================== 配置与常量 ====================
SCRIPT_VERSION = "1.0.0"
CK_KEY = "hzlt_data"
BASE_URL = "https://app.hongze.net"
TASK_ID = "2141772"
SCRIPT_NAME = "洪泽论坛"

UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 15_4_1 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 "
    "MAGAPPX|6.3.2-10.3-87|iOS 15.4.1 iPhone 13 mini|hongze|"
    "45DA4C6D-F1C2-404A-BAFE-C69B88C31DBC|"
    "fa4cd12d26db7d9e4d06d06bdc6d7fd7|"
    "fc8d25d0b5cb8fec7e5da0ce1214e42a|91f2080626aef6a3322e291d6f039e6e"
)


ANNOUNCEMENT_URL = "https://raw.githubusercontent.com/3288588344/toulu/refs/heads/main/tl.json"

# 接口
API_MY_CENTER = "/mag/user/v1/user/myCenter"
API_SIGN_IN = "/mag/sign/v1/sign/sign"
API_SHARE = "/mag/user/v1/share/successCallBack"
API_REWARD = "/mag/user/v1/GradeScore/getScoreTaskReward"
API_APPLAUD = "/mag/circle/v1/show/contentAddApplaud"

ACTION_GAP = [2, 5]       # 任务之间间隔(秒)
ACCOUNT_GAP = [5, 10]     # 账号之间间隔(秒)
SHARE_COUNT = 5            # 分享次数


# ==================== 通知 ====================
def safe_print(text):
    """安全打印，处理编码问题"""
    try:
        print(text)
    except UnicodeEncodeError:
        clean = text.encode("utf-8", errors="replace").decode("utf-8")
        print(clean)


try:
    from notify import send as _notify_send

    def notify(title, subtitle="", body=""):
        safe_print(f"\n====[Notice] {title}====\n{subtitle}\n{body}\n")
        txt = f"{subtitle}\n{body}" if subtitle else body
        _notify_send(title, txt)
except ImportError:
    def notify(title, subtitle="", body=""):
        safe_print(f"\n====[Notice] {title}====\n{subtitle}\n{body}\n")


# ==================== 公告 ====================
def fetch_announcement():
    """从远程URL获取公告内容, 支持超时重试和备用镜像"""
    if not ANNOUNCEMENT_URL:
        return None
    # 自动修正 GitHub blob 链接为 raw 链接
    url = ANNOUNCEMENT_URL
    if "github.com" in url and "/blob/" in url:
        url = url.replace("github.com", "raw.githubusercontent.com").replace("/blob/", "/", 1)
        debug(f"公告URL自动转换: {ANNOUNCEMENT_URL} -> {url}")

    # 构建备用 URL 列表（raw.githubusercontent.com 超时时尝试镜像）
    urls = [url]
    if "raw.githubusercontent.com" in url:
        # 提取 user/repo/branch/path
        m = re.match(r'https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/(?:refs/heads/)?([^/]+)/(.+)', url)
        if m:
            user, repo, branch, path = m.groups()
            # jsDelivr CDN（国内可用）
            urls.append(f"https://cdn.jsdelivr.net/gh/{user}/{repo}@{branch}/{path}")
            # gitee 镜像（备选）
            urls.append(f"https://gitee.com/{user}/{repo}/raw/{branch}/{path}")

    for try_url in urls:
        for attempt in range(3):
            try:
                debug(f"获取公告({attempt+1}/3): {try_url}")
                resp = requests.get(try_url, timeout=15)
                if resp.status_code == 200:
                    data = resp.json()
                    return render_announcement(data)
            except Exception as e:
                debug(f"获取公告重试({attempt+1}/3): {e}")
                if attempt < 2:
                    sleep_ms(2000)
    return None


def render_announcement(data):
    """动态渲染公告内容, 不写死任何字段名"""
    if data is None:
        return None
    if isinstance(data, str):
        return data.strip()
    if isinstance(data, list):
        return "\n".join(str(item) for item in data)
    if not isinstance(data, dict):
        return str(data)

    lines = []

    # 优先提取公告正文（尝试常见字段名，不写死）
    note_keys = ("author_note", "announcement", "content", "note", "msg", "message", "text")
    note = ""
    for k in note_keys:
        v = data.get(k)
        if isinstance(v, str) and v.strip():
            note = v.strip()
            break

    if note:
        lines.append(note)
        lines.append("")

    # 动态遍历其余字段
    for key, val in data.items():
        if key in note_keys and isinstance(val, str):
            continue
        if not val:
            continue

        label = prettify_key(key)
        if isinstance(val, dict):
            lines.append(SEP_EQ)
            lines.append(f"[{label}]")
            for sub_k, sub_v in val.items():
                if not sub_v:
                    continue
                sub_label = prettify_key(sub_k)
                if isinstance(sub_v, dict):
                    # 如 qq_channel: {url, description}
                    parts = [f"{sub_k2}: {v2}" for sub_k2, v2 in sub_v.items() if v2]
                    lines.append(f"{sub_label}: {' | '.join(parts)}")
                elif isinstance(sub_v, list):
                    lines.append(f"{sub_label}: {', '.join(str(x) for x in sub_v)}")
                else:
                    lines.append(f"{sub_label}: {sub_v}")
        elif isinstance(val, list):
            lines.append(SEP_EQ)
            lines.append(f"[{label}]")
            for item in val:
                lines.append(f"  - {item}")
        else:
            lines.append(f"{label}: {val}")

    return "\n".join(lines) if lines else None


def prettify_key(key):
    """将 key 美化为可读标签: wechat_official_account -> Wechat Official Account"""
    return key.replace("_", " ").replace("-", " ").title()


def show_announcement():
    """获取并显示公告"""
    announcement = fetch_announcement()
    if announcement:
        print("\n" + SEP_EQ)
        print("[Announcement]")
        print(SEP_EQ)
        print(announcement)
        print(SEP_EQ + "\n")
    return announcement


# ==================== 工具函数 ====================
def get_term_width() -> int:
    """获取终端宽度, 最小40, 默认80, 失败时回退80"""
    try:
        import shutil
        w = shutil.get_terminal_size(fallback=(80, 24)).columns
        return max(40, w)
    except Exception:
        return 80


TERM_W = get_term_width()
SEP_EQ = "=" * TERM_W
SEP_DASH = "─" * TERM_W


def log(*args):
    safe_print("\n".join(str(a) for a in args))


def debug(content):
    if os.environ.get("hzlt_debug", "false").lower() != "true":
        return
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    log(f"[DEBUG] {text}")


def task_off(k):
    """任务开关: 环境变量设为 false/0/FALSE 才关闭, 未设置默认开启"""
    v = os.environ.get(k)
    return v in ("false", "0", "FALSE", "False")


def sleep_ms(ms):
    time.sleep(ms / 1000)


def jitter(min_max):
    """生成随机毫秒数"""
    min_s, max_s = min_max
    return int((min_s + random.random() * (max_s - min_s)) * 1000)


def sleep_jitter(min_max):
    sleep_ms(jitter(min_max))


def safe_json(s):
    try:
        return json.loads(s)
    except Exception:
        return None


def classify(msg, done_label=None):
    """对接口返回消息进行分类, 返回统一格式"""
    m = str(msg or "")
    if not m:
        return {"e": "⚠️", "t": "未成功"}
    if re.search(r"已签|has sign", m, re.I):
        return {"e": "✅", "t": "已签到"}
    if re.search(r"Duplicate entry|已领取|已申领|已参与|已参加|已报名|已完成|重复|repeat|already", m, re.I):
        return {"e": "✅", "t": done_label or "已完成"}
    if re.search(r"无.*次数|没有.*次数|次数.*(用完|不足|为0)|达到?.*上限|已达.*上限|超(出|过).*次数|reach limit|out of limit|上限", m, re.I):
        return {"e": "✅", "t": "已达上限"}
    if re.search(r"售罄|领完|抢完|发完|抢光|领光|out of stock|库存(不足)?|no stock|sold out|stock", m, re.I):
        return {"e": "⚠️", "t": "已领完"}
    if re.search(r"资格|不满足|未满足|不符合|无权限|没有权限|没有资格|not (match|qualified)|不在.*(范围|名单)|未达条件", m, re.I):
        return {"e": "⚠️", "t": "没资格"}
    return {"e": "⚠️", "t": (m[:30] + "…") if len(m) > 30 else m}


def get_random_number():
    """生成随机 content_id（1000 ~ 90000）"""
    return random.randint(1000, 90000)


# ==================== 多账号解析 ====================
def parse_accounts():
    """解析环境变量中的多账号，支持 JSON 数组、& 分割、换行分割"""
    raw = os.environ.get(CK_KEY, "").strip()
    if not raw:
        return []

    # 尝试 JSON 数组解析
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [acc if isinstance(acc, dict) else {"token": acc} for acc in parsed]
    except (json.JSONDecodeError, TypeError):
        pass

    # 退化为 token 字符串, 用 & 或换行分割, 支持 token#备注 语法
    sids = re.split(r'[&\n]+', raw)
    accounts = []
    seen = set()
    for sid in sids:
        sid = sid.strip()
        if not sid or sid in seen:
            continue
        seen.add(sid)
        if "#" in sid:
            token, remark = sid.split("#", 1)
            token = token.strip()
            remark = remark.strip()
            if token:
                accounts.append({"token": token, "userName": remark})
        else:
            accounts.append({"token": sid})
    return accounts


# ==================== 账号上下文 ====================
class HZLTContext:
    """洪泽论坛账号上下文，每个账号独立"""

    def __init__(self, user: Dict[str, Any], index: int):
        self.index = index
        self.token = user.get("token", "") or user.get("cookie", "") or ""
        self.user_id = user.get("userId", "")
        self.user_name = user.get("userName", "")
        self.avatar = user.get("avatar", "")
        self.ck_status = True
        self.results = []
        self.session = requests.Session()
        self.masked_token = self.token[:6] + "***" if len(self.token) > 6 else self.token

        self.session.headers.update({
            "Host": "app.hongze.net",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Accept": "*/*",
            "User-Agent": UA,
            "Accept-Language": "zh-CN,zh-Hans;q=0.9",
            "X-Requested-With": "XMLHttpRequest",
            "Cookie": self.token,
        })

    def http_req(self, method, url, body=None, data_type="form"):
        """发送 HTTP 请求, 返回 {"status": int, "body": str}"""
        if url.startswith("/") or url.startswith(":"):
            full_url = BASE_URL + url
        else:
            full_url = url

        headers = dict(self.session.headers)
        data = None
        if body is not None:
            if data_type == "json":
                headers["Content-Type"] = "application/json;charset=UTF-8"
                data = json.dumps(body, separators=(",", ":")) if isinstance(body, dict) else body
            else:
                data = body

        try:
            debug(f"请求: {method} {full_url}")
            resp = self.session.request(method.upper(), full_url, headers=headers, data=data, timeout=15)
            debug(f"响应: {resp.text[:500]}")
            return {"status": resp.status_code, "body": resp.text}
        except Exception as e:
            self.ck_status = False
            debug(f"请求异常: {method} {full_url} -> {e}")
            return {"status": 0, "body": str(e)}

    def log_result(self, text):
        self.results.append(text)

    def get_results(self):
        return self.results


# ==================== 任务:每日签到 ====================
def task_sign_in(ctx):
    tag = "每日签到"
    try:
        r = ctx.http_req("GET", API_SIGN_IN)
        j = safe_json(r["body"])
        if not j:
            ctx.log_result(f"❌ {tag}:无响应")
            debug(f"{tag} 响应: {r['body'][:300]}")
            return

        sign_msg = j.get("msg") or (j.get("data") or {}).get("des", "")
        if not j.get("success", True) and j.get("code", 0) != 0:
            st = classify(j.get("msg") or j.get("Message"), "已签到")
            ctx.log_result(f"{st['e']} {tag}:{st['t']}")
            ctx.ck_status = False
            if st["e"] != "✅":
                debug(f"{tag} 响应: {r['body'][:300]}")
            return

        ctx.log_result(f"✅ {tag}:成功 {sign_msg}")
    except Exception as e:
        ctx.log_result(f"❌ {tag}:异常")
        log(f"[ERROR] {tag}: {e}")


# ==================== 任务:每日点赞 ====================
def task_applaud(ctx):
    tag = "每日点赞"
    try:
        r = ctx.http_req("POST", API_APPLAUD, body={"content_id": get_random_number()}, data_type="form")
        j = safe_json(r["body"])
        if not j:
            ctx.log_result(f"❌ {tag}:无响应")
            debug(f"{tag} 响应: {r['body'][:300]}")
            return

        if j.get("success"):
            ward = j.get("ward_toast") or {}
            msg = (ward.get("title", "") + ward.get("des", "")) or "今日点赞任务已完成"
            ctx.log_result(f"✅ {tag}:成功 {msg}")
        else:
            st = classify(j.get("msg"), "已完成")
            ctx.log_result(f"{st['e']} {tag}:{st['t']}")
            if st["e"] != "✅":
                debug(f"{tag} 响应: {r['body'][:300]}")
    except Exception as e:
        ctx.log_result(f"❌ {tag}:异常")
        log(f"[ERROR] {tag}: {e}")


# ==================== 任务:分享(5次) ====================
def task_share(ctx):
    tag = "分享任务"
    try:
        success = 0
        for i in range(1, SHARE_COUNT + 1):
            r = ctx.http_req("GET", API_SHARE)
            j = safe_json(r["body"])
            if j and j.get("success"):
                success += 1
            else:
                st = classify(j.get("msg") if j else None, "已分享")
                if st["e"] != "✅":
                    debug(f"{tag} 第{i}次: {r['body'][:200]}")
            sleep_jitter(ACTION_GAP)

        if success == SHARE_COUNT:
            ctx.log_result(f"✅ {tag}:成功({success}/{SHARE_COUNT})")
        elif success > 0:
            ctx.log_result(f"⚠️ {tag}:部分成功({success}/{SHARE_COUNT})")
        else:
            ctx.log_result(f"❌ {tag}:全部失败")
            ctx.ck_status = False
    except Exception as e:
        ctx.log_result(f"❌ {tag}:异常")
        log(f"[ERROR] {tag}: {e}")


# ==================== 任务:领取分享任务奖励 ====================
def task_reward(ctx):
    tag = "领取奖励"
    try:
        r = ctx.http_req("GET", f"{API_REWARD}?id={TASK_ID}")
        j = safe_json(r["body"])
        if not j:
            ctx.log_result(f"❌ {tag}:无响应")
            debug(f"{tag} 响应: {r['body'][:300]}")
            return

        if j.get("success"):
            ctx.log_result(f"✅ {tag}:成功 {j.get('msg', '')}")
        else:
            st = classify(j.get("msg"), "已领取")
            ctx.log_result(f"{st['e']} {tag}:{st['t']}")
            if st["e"] != "✅":
                debug(f"{tag} 响应: {r['body'][:300]}")
    except Exception as e:
        ctx.log_result(f"❌ {tag}:异常")
        log(f"[ERROR] {tag}: {e}")


# ==================== 积分统计 ====================
def task_summary(ctx):
    """获取签到前后积分变化"""
    tag = "积分统计"
    try:
        r = ctx.http_req("GET", API_MY_CENTER)
        j = safe_json(r["body"])
        if j and j.get("success"):
            data = j.get("data") or {}
            return data.get("name", ""), data.get("score", 0)
    except Exception as e:
        debug(f"{tag}: {e}")
    return "", 0


# ==================== 单个账号执行 ====================
def run_account(user, account_index, total_accounts):
    """执行单个账号的所有任务"""
    ctx = HZLTContext(user, account_index)

    log(f"\n{SEP_EQ}")
    log(f"[账号 {account_index}/{total_accounts}] {ctx.masked_token}")
    log(SEP_EQ)

    # 登录验证
    name, score = "", 0
    for attempt in range(2):
        if attempt > 0:
            sleep_ms(3000)
        try:
            name_before, score_before = task_summary(ctx)
            if name_before:
                name = name_before
                score = score_before
                log(f"[INFO] 用户: {name}, 积分: {score_before}")
                break
            else:
                ctx.ck_status = False
                ctx.log_result(f"🚫 登录态失效: token 已过期,请重新抓取")
                debug(f"islogin 响应: name 为空")
                return ctx
        except Exception as e:
            debug(f"登录验证 重试 {attempt+1}/2: {e}")

    if not name:
        ctx.ck_status = False
        ctx.log_result(f"⚠️ 网络异常: 多次请求超时")
        return ctx

    # 任务列表
    tasks = [
        ("hzlt_task_signin", lambda: task_sign_in(ctx)),
        ("hzlt_task_applaud", lambda: task_applaud(ctx)),
        ("hzlt_task_share", lambda: task_share(ctx)),
        ("hzlt_task_reward", lambda: task_reward(ctx)),
    ]

    ran = 0
    for key, run in tasks:
        if task_off(key):
            log(f"[SKIP] {key} 已关闭")
            continue
        if ran > 0:
            sleep_jitter(ACTION_GAP)
        ran += 1
        run()

    if not ran:
        ctx.log_result("ℹ️ 所有任务均已关闭")
        return ctx

    # 积分变化
    if ctx.ck_status:
        sleep_jitter([2, 4])
        _, score_after = task_summary(ctx)
        delta = score_after - score
        ctx.log_result(f"📊 积分: {score}+{delta}")

    return ctx


# ==================== 主流程 ====================
def main():
    accounts = parse_accounts()
    if not accounts:
        notify(SCRIPT_NAME, "🚫 缺少 Cookie", "请先抓取 token 并设置到环境变量 hzlt_data\n格式: JSON数组 或 token1&token2")
        return

    log(f"[INFO] 脚本版本 {SCRIPT_VERSION}")
    log(f"[INFO] 共检测到 {len(accounts)} 个账号")

    # 显示公告（只显示一次）
    show_announcement()

    all_results = []
    for i, acc in enumerate(accounts, 1):
        ctx = run_account(acc, i, len(accounts))
        all_results.append({
            "index": i,
            "masked_token": ctx.masked_token,
            "results": ctx.get_results(),
            "ck_status": ctx.ck_status,
            "user_name": ctx.user_name,
        })

        # 账号之间添加间隔
        if i < len(accounts):
            gap = jitter(ACCOUNT_GAP)
            log(f"\n[INFO] 账号间隔 {gap/1000:.1f}s...")
            sleep_ms(gap)

    # 汇总通知
    summary_lines = []
    succ_count = sum(1 for a in all_results if a["ck_status"])
    for ar in all_results:
        status = "✅" if ar["ck_status"] else "❌"
        summary_lines.append(f"\n{SEP_DASH}")
        summary_lines.append(f"{status} [账号 {ar['index']}] {ar['user_name'] or ar['masked_token']}")
        if not ar["results"]:
            summary_lines.append("  无执行结果")
        for res in ar["results"]:
            summary_lines.append(f"  {res}")
    summary_lines.append(f"\n{SEP_DASH}")
    summary_lines.append(f"\n📊 总计: {len(accounts)} 个账号，成功 {succ_count} 个，失败 {len(accounts) - succ_count} 个")

    notify_body = "\n".join(summary_lines)
    notify(f"{SCRIPT_NAME} 任务汇总", f"共 {len(accounts)} 个账号", notify_body)

    # 控制台也输出汇总
    log(f"\n{SEP_EQ}")
    log("[汇总结果]")
    log(SEP_EQ)
    log(notify_body)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log(f"[ERROR] 主流程异常: {e}")
        notify(SCRIPT_NAME, "❌ 运行异常", str(e))