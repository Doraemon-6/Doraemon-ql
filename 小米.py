"""
小米脚本
自动完成活动任务并抽奖

cron: 30 8 * * *
new Env('小米抽奖');

配置说明:
1. 先用抓包工具抓取小米商城 APP → 狂欢礼 → 抽奖活动页的 Cookie 与活动配置
2. 在青龙面板「环境变量」中添加 MILOTTERY_DATA，值为抓取的 JSON 字符串
3. 多账号: 多个账号配置用 & 分割，如: json1&json2&json3
4. 调试模式: 添加环境变量 MILOTTERY_DEBUG=true
"""

import os
import json
import time
import random
import re
import requests

# ==================== 通知模块 ====================
_send = None
try:
    from notify import send as _send
except ImportError:
    try:
        from sendNotify import send as _send
    except ImportError:
        _send = None


def _safe_send(title, content):
    """安全发送通知，失败不影响主流程（控制台打印已在 notify 中处理）"""
    if not _send:
        return
    try:
        _send(title, content)
    except SystemExit:
        pass
    except Exception:
        pass

# ==================== 常量 ====================
API = "https://shop-api.retail.mi.com"
ACT_API = "https://act-api.retail.mi.com"
SUPPORTED_TASK_TYPES = [101, 200]

# ==================== 工具函数 ====================
def log(msg):
    print(f"[tips] {msg}")


def debug(msg):
    if os.environ.get("MILOTTERY_DEBUG", "").lower() == "true":
        content = msg if isinstance(msg, str) else json.dumps(msg, ensure_ascii=False)
        print(f"[日志] {content}")


def notify(title, body=""):
    # 始终打印到控制台，确保日志可见
    print(f"\n====📣{title}====\n{body}\n")
    _safe_send(title, body)


def clean_headers(source):
    result = {}
    for key, value in (source or {}).items():
        if re.match(r"^(content-length|host|connection|accept-encoding)$", key, re.I) or key.startswith(":"):
            continue
        result[key] = value
    return result


def get_header(headers, name):
    for key in (headers or {}):
        if key.lower() == name.lower():
            return headers[key]
    return ""


def set_header(headers, name, value):
    for key in list(headers.keys()):
        if key.lower() == name.lower():
            headers[key] = value
            return
    headers[name] = value


def request_post(url, source_headers, body, extra_headers=None):
    headers = clean_headers(source_headers or {})
    set_header(headers, "content-type", "application/json")
    for key, value in (extra_headers or {}).items():
        set_header(headers, key, value)
    try:
        data = body if isinstance(body, str) else json.dumps(body)
        resp = requests.post(url, headers=headers, data=data, timeout=30)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        debug(f"[{url}] request error: {e}")
        return None


def message_of(result):
    if not result:
        return "网络无响应"
    return result.get("message") or result.get("msg") or f"code={result.get('code')}"


def extract_tasks(root):
    tasks = {}

    def walk(value):
        if not value or not isinstance(value, (dict, list)):
            return
        if isinstance(value, list):
            for item in value:
                walk(item)
            return
        if value.get("taskId") is not None and value.get("actId") is not None and value.get("taskType") is not None:
            tid = value["taskId"]
            previous = tasks.get(tid)
            if not previous or int(value.get("serverTime", 0)) >= int(previous.get("serverTime", 0)):
                tasks[tid] = value
        for v in value.values():
            if isinstance(v, (dict, list)):
                walk(v)

    walk(root)
    return list(tasks.values())


# ==================== 核心逻辑 ====================
def query_tasks(auth):
    url = auth.get("url") or (API + "/mtop/navi/venue/batch")
    result = request_post(url, auth.get("headers"), auth.get("body"))
    if not result:
        notify("小米抽奖", "❌ 查询任务失败，网络无响应，请稍后重试")
        return None
    if int(result.get("code", -1)) != 0:
        msg = result.get("message") or result.get("msg") or "未知错误"
        notify("小米抽奖", f"❌ 查询任务失败：{msg}；若提示未登录，请重进活动页抓取")
        debug(f"query raw: {json.dumps(result)[:500]}")
        return None
    return result


def complete_task(auth, task):
    start = request_post(
        API + "/mtop/mf/act/infinite/do",
        auth.get("headers"),
        [{}, {"actId": task["actId"], "taskId": task["taskId"]}]
    )
    if not start or int(start.get("code", -1)) != 0 or not start.get("data") or not start["data"].get("taskToken"):
        return {"ok": False, "message": message_of(start)}

    if int(task.get("taskType", 0)) == 200:
        min_seconds = max(5, int(float(task.get("duration", 5))))
        wait_ms = random.randint(min_seconds * 1000, (min_seconds + 3) * 1000)
        debug(f"browse wait {wait_ms}ms: {task.get('taskName') or task.get('taskId')}")
        time.sleep(wait_ms / 1000)
        task_api = ACT_API if int(task.get("subType", 0)) == 2 else API
        extra_headers = {"needlogin": "true"} if task_api == ACT_API else {}
        done = request_post(
            task_api + "/mtop/act/lego/task/done/v2",
            auth.get("headers"),
            [{}, {"taskToken": start["data"]["taskToken"], "taskType": str(task["taskType"])}],
            extra_headers
        )
        return {"ok": bool(done and int(done.get("code", -1)) == 0), "message": message_of(done)}

    time.sleep(1.2)
    done = request_post(
        API + "/mtop/mf/act/infinite/done",
        auth.get("headers"),
        [{}, {
            "taskToken": start["data"]["taskToken"],
            "actId": task["actId"],
            "taskType": task["taskType"]
        }]
    )
    return {"ok": bool(done and int(done.get("code", -1)) == 0), "message": message_of(done)}


def draw(auth, task):
    start = request_post(
        API + "/mtop/mf/act/infinite/do",
        auth.get("headers"),
        [{}, {"actId": task["actId"], "taskId": task["taskId"]}]
    )
    if not start or int(start.get("code", -1)) != 0 or not start.get("data") or not start["data"].get("taskToken"):
        return {"ok": False, "message": message_of(start), "awards": []}

    done = request_post(
        API + "/mtop/mf/act/infinite/done",
        auth.get("headers"),
        [{}, {
            "actId": task["actId"],
            "taskToken": start["data"]["taskToken"],
            "taskType": task["taskType"],
            "extra": {"privacyAuth": True}
        }]
    )
    return {
        "ok": bool(done and int(done.get("code", -1)) == 0),
        "message": message_of(done),
        "awards": (done and done.get("data") and done["data"].get("awardList")) or []
    }


def run_account(auth_data, index=1):
    prefix = f"【账号{index}】" if index > 1 else ""
    log(f"{prefix}开始执行")

    try:
        auth = json.loads(auth_data) if isinstance(auth_data, str) else auth_data
    except Exception as e:
        notify("小米抽奖", f"{prefix}🚫 Cookie 解析失败：{e}")
        return

    if not auth.get("body") or not get_header(auth.get("headers"), "cookie"):
        notify("小米抽奖", f"{prefix}🚫 Cookie 不完整，请重新进入抽奖活动页抓取")
        return

    first = query_tasks(auth)
    if not first:
        return

    tasks = extract_tasks(first)
    lottery = None
    for task in tasks:
        if int(task.get("taskType", 0)) == 128:
            lottery = task
            break

    if not lottery:
        notify("小米抽奖", f"{prefix}⚠️ 未找到抽奖活动，活动配置可能已更新，请重进活动页抓取")
        debug(f"task query raw: {json.dumps(first)[:500]}")
        return

    now = int(lottery.get("serverTime", time.time() * 1000))
    if (lottery.get("startTime") and now < int(lottery["startTime"])) or (lottery.get("endTime") and now > int(lottery["endTime"])):
        notify("小米抽奖", f"{prefix}⚠️ 活动不在有效期，请进入当前抽奖活动页重新抓取配置")
        return

    task_result = {"done": 0, "skipped": 0, "failed": []}
    action_count = 0

    for task in tasks:
        if int(task.get("taskType", 0)) not in SUPPORTED_TASK_TYPES:
            continue
        remaining = max(0, int(task.get("totalNumber", 0)) - int(task.get("finishedNumber", 0)))
        if not remaining:
            task_result["skipped"] += 1
            continue
        count = min(remaining, int(task.get("upperLimit", remaining)), 10)
        for i in range(count):
            if action_count > 0:
                gap = random.randint(1200, 3500)
                debug(f"task gap {gap}ms")
                time.sleep(gap / 1000)
            result = complete_task(auth, task)
            action_count += 1
            if result["ok"]:
                task_result["done"] += 1
            else:
                task_result["failed"].append(f"{task.get('taskName') or task.get('taskId')}: {result['message']}")
                break

    refreshed = query_tasks(auth)
    if not refreshed:
        return

    tasks = extract_tasks(refreshed)
    draw_task = None
    for task in tasks:
        if int(task.get("taskType", 0)) == 128:
            draw_task = task
            break

    if not draw_task:
        notify("小米抽奖", f"{prefix}⚠️ 任务已处理，重新查询后未找到抽奖任务")
        return

    single_cost = max(1, int(draw_task.get("singleCostScores", 1)))
    available = int(float(draw_task.get("scores", 0))) // single_cost
    draw_limit = max(0, int(draw_task.get("totalNumber", 0)) - int(draw_task.get("finishedNumber", 0)))
    draw_count = min(available, draw_limit, 30)

    draw_result = {"count": 0, "empty": 0, "prizes": [], "failed": ""}
    for i in range(draw_count):
        result = draw(auth, draw_task)
        if not result["ok"]:
            draw_result["failed"] = result["message"]
            break
        draw_result["count"] += 1
        awards = [a for a in result["awards"] if int(a.get("awardType", 0)) != 0]
        if not awards:
            draw_result["empty"] += 1
        for award in awards:
            name = award.get("customAwardName") or award.get("awardName") or "奖励"
            value = f" +{award['awardValue']}" if award.get("awardValue") and str(award["awardValue"]) != "1" else ""
            draw_result["prizes"].append(f"{name}{value}")
        if i + 1 < draw_count:
            time.sleep(2.8)

    lines = [
        f"任务完成 {task_result['done']} 次{(' · 已完成 ' + str(task_result['skipped']) + ' 项') if task_result['skipped'] else ''}",
        f"抽奖 {draw_result['count']}/{draw_count} 次{(' · 未中奖 ' + str(draw_result['empty']) + ' 次') if draw_result['empty'] else ''}",
    ]
    if draw_result["prizes"]:
        lines.append(f"🎁 {'、'.join(draw_result['prizes'])}")
    if task_result["failed"]:
        lines.append(f"⚠️ {task_result['failed'][0]}")
    if draw_result["failed"]:
        lines.append(f"⚠️ 抽奖中止: {draw_result['failed']}")

    ok = not task_result["failed"] and not draw_result["failed"]
    title = "✅ 执行完成" if ok else "⚠️ 部分完成"
    notify(f"小米抽奖{prefix}", f"{title}\n" + "\n".join(lines))


# ==================== 账号读取 ====================
def show_announcement():
    """运行前提示公告"""
    url = "https://raw.githubusercontent.com/3288588344/toulu/refs/heads/main/tl.json"
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        lines = ["\n========== 公告 =========="]
        res = data.get("resources", {})
        if res.get("github"):
            lines.append(f"GitHub: {res['github']}")
        if res.get("homepage"):
            lines.append(f"主页: {res['homepage']}")
        comm = data.get("community", {})
        if comm.get("telegram_channel"):
            lines.append(f"Telegram: {comm['telegram_channel']}")
        qq = comm.get("qq_channel", {})
        if qq.get("url"):
            lines.append(f"QQ频道: {qq['url']} ({qq.get('description', '')})")
        contact = data.get("contact", {})
        if contact.get("wechat_official_account"):
            lines.append(f"公众号: {contact['wechat_official_account']}")
        if contact.get("personal_wechat"):
            lines.append(f"个人微信: {contact['personal_wechat']}")
        if contact.get("email"):
            lines.append(f"邮箱: {contact['email']}")
        services = data.get("services", {})
        svc_list = [v for k, v in services.items() if v]
        if svc_list:
            lines.append(f"服务: {'、'.join(svc_list)}")
        note = data.get("author_note")
        if note:
            lines.append(f"备注: {note}")
        lines.append("==========================\n")
        print("\n".join(lines))
    except Exception as e:
        debug(f"公告获取失败: {e}")


def get_accounts():
    """从青龙面板环境变量读取配置，多账号用 & 分割"""
    accounts = []
    raw = os.environ.get("MILOTTERY_DATA", "")
    if not raw:
        return accounts
    for part in raw.split("&"):
        part = part.strip()
        if part:
            accounts.append(part)
    return accounts


# ==================== 入口 ====================
def main():
    show_announcement()
    log("小米脚本启动")
    accounts = get_accounts()
    if not accounts:
        notify("小米抽奖", "🚫 未找到配置，请在青龙面板环境变量中添加 MILOTTERY_DATA")
        return
    for i, auth_data in enumerate(accounts, start=1):
        run_account(auth_data, index=i)


if __name__ == "__main__":
    main()