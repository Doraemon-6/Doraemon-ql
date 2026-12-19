#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一点万象 - 万象星签到脚本（青龙面板优化版）
变量名: MIXC_PARAMS（JSON格式环境变量）
"""

import os
import sys
import json
import time
import hashlib
import base64
import urllib.parse
import urllib.request
from datetime import datetime

# ==================== 配置区 ====================
ENV_KEY = "MIXC_PARAMS"
SECRET = "P@Gkbu0shTNHjhM!7F"

# ==================== 工具函数 ====================

def log(msg):
    """打印日志（兼容青龙面板）"""
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}")
    sys.stdout.flush()

def notify(title, subtitle, body):
    """发送通知（兼容青龙面板 sendNotify）"""
    log(f"[通知] {title} - {subtitle}")
    try:
        from sendNotify import send
        send(title, f"{subtitle}\n{body}")
    except ImportError:
        pass

def read_cfg():
    """从环境变量读取配置（仅使用 os.environ）"""
    env_data = os.environ.get(ENV_KEY, "").strip()
    if not env_data:
        return None
    try:
        return json.loads(env_data)
    except Exception as e:
        log(f"解析环境变量 {ENV_KEY} 失败: {e}")
        return None

def md5(string):
    """MD5 加密"""
    return hashlib.md5(string.encode("utf-8")).hexdigest()

def calc_sign(p):
    """计算签名"""
    keys = sorted(p.keys())
    t = ""
    for k in keys:
        v = p[k]
        if v or v == 0 or v == "":
            t += f"{k}={v}&"
    return md5(t + SECRET)

def now_date():
    """获取当前时间字符串"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def b64encode(string):
    """Base64 编码"""
    return base64.b64encode(string.encode("utf-8")).decode("utf-8")

def build_body(p):
    """构建表单数据"""
    parts = []
    for k, v in p.items():
        parts.append(f"{k}={urllib.parse.quote(str(v), safe='')}")
    return "&".join(parts)

def http_post(url, headers, body):
    """发送 POST 请求"""
    req = urllib.request.Request(url, data=body.encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return None, response.read().decode("utf-8")
    except Exception as e:
        return str(e), None

# ==================== 核心逻辑 ====================

def do_sign():
    """执行签到"""
    cfg = read_cfg()
    if not cfg or not cfg.get("token"):
        notify("万象星签到", "未配置参数",
               f"请在青龙面板环境变量设置 {ENV_KEY}，格式为 JSON 字符串，包含 token、mallNo、deviceParams 等字段")
        return

    ms = int(time.time() * 1000)

    p = {
        "X-Mixc-Swimlane": cfg.get("X-Mixc-Swimlane", "s1"),
        "action": "mixc.app.memberSign.sign",
        "apiVersion": cfg.get("apiVersion", "1.0"),
        "appId": cfg.get("appId", "68a91a5bac6a4f3e91bf4b42856785c6"),
        "appVersion": cfg.get("appVersion", "4.2.0"),
        "date": now_date(),
        "deviceParams": cfg.get("deviceParams", ""),
        "imei": cfg.get("imei", ""),
        "mallNo": cfg.get("mallNo", ""),
        "osVersion": cfg.get("osVersion", "26.5"),
        "params": b64encode(json.dumps({"mallNo": cfg.get("mallNo", "")})),
        "platform": "h5",
        "t": str(ms),
        "timestamp": str(ms + 3),
        "token": cfg.get("token", "")
    }

    p["sign"] = calc_sign(p)

    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) crland/4.4.0 grayscale/0 /MIXCAPP/4.2.0 AnalysysAgent/Hybrid",
        "Origin": "https://app.mixcapp.com",
        "Referer": f"https://app.mixcapp.com/m/m-{cfg.get('mallNo', '')}/signIn?mallNo={cfg.get('mallNo', '')}",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh-Hans;q=0.9"
    }

    log("正在发送签到请求...")
    err, body = http_post("https://app.mixcapp.com/mixc/gateway", headers, build_body(p))

    if err:
        notify("万象星签到", "请求异常", str(err))
        return

    try:
        r = json.loads(body)
    except Exception:
        notify("万象星签到", "解析失败", (body or "")[:200])
        return

    if r.get("code") == 0 and r.get("data"):
        data = r["data"]
        got = data.get("point")
        if got is None and data.get("signDataMap"):
            got = data["signDataMap"].get("todayPoint")
        total = data.get("userPoints", "")
        msg = f"本次+{got}积分"
        if total != "":
            msg += f" · 当前{total}"
        notify("万象星签到", "签到成功", msg)

    elif r.get("message") and "已签到" in r["message"]:
        notify("万象星签到", "今日已签到", r["message"])

    elif r.get("message") and ("频繁" in r["message"] or "稍后" in r["message"]):
        notify("万象星签到", "请求频繁", r["message"] + "（今日大概率已签到，稍后再看）")

    elif r.get("code") == 401 or (r.get("message") and ("登录" in r["message"] or "token" in r["message"])):
        notify("万象星签到", "登录态失效", "请更新环境变量 MIXC_PARAMS 中的 token")

    else:
        notify("万象星签到", "签到失败", f"code={r.get('code', 'unknown')} {r.get('message', '')}")

# ==================== 参数捕获说明 ====================

def show_help():
    """显示参数配置帮助"""
    help_text = """
参数配置说明：
由于青龙面板无法直接拦截 App 请求，需要通过以下方式获取参数：

方法1：使用抓包工具（Charles、Fiddler、Stream）
1. 配置手机代理，抓包一点万象App
2. 进入签到页面，找到请求 https://app.mixcapp.com/mixc/gateway
3. 提取以下字段的值：
   - token
   - mallNo
   - deviceParams
   - X-Mixc-Swimlane
   - appVersion
   - imei
   - osVersion
4. 在青龙面板 -> 环境变量中新增：
   名称: MIXC_PARAMS
   值: {"token":"xxx","mallNo":"xxx","deviceParams":"xxx",...}

方法2：使用代理脚本（Surge/QuantumultX/Loon）
1. 先用原版 JS 脚本在手机上捕获参数
2. 从持久化存储中导出 JSON 数据
3. 将 JSON 数据设置到青龙面板环境变量
"""
    for line in help_text.strip().split("\n"):
        log(line)

# ==================== 公告 ====================

def get_announcement():
    """获取远程公告（失败不影响签到）"""
    url = "https://raw.githubusercontent.com/Doraemon-6/Doraemon-ql/main/tl.json"
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            if resp.status == 200:
                text = resp.read().decode("utf-8").strip()
                if text:
                    log(f"公告: {text}")
                    return
    except Exception:
        pass
    log("By 微信公众号: 哆啦A梦的藏宝箱")

# ==================== 主入口 ====================

def main():
    log("一点万象 - 万象星签到")

    # 检查命令行参数
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help", "help"):
        show_help()
        return

    # 检查是否已配置参数
    cfg = read_cfg()
    if not cfg:
        log("未检测到配置参数！")
        show_help()
        notify("万象星签到", "未配置参数",
               f"请在青龙面板环境变量中设置 {ENV_KEY}")
        return

    log(f"当前配置商场: {cfg.get('mallNo', 'unknown')}")
    log(f"Token 前8位: {cfg.get('token', '')[:8]}...")

    # 获取公告（失败不阻断签到）
    try:
        get_announcement()
    except Exception as e:
        log(f"获取公告失败，继续执行签到: {e}")

    # 执行签到
    do_sign()

    log("签到流程结束")

if __name__ == "__main__":
    main()
