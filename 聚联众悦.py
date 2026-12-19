#入口:https://user.fenxiao188.com/wap/891/pages/index/index?inviter_id=61907&ird=216
#抓包user.fenxiao188.com/wap/891/api/apps/creditSign/index/sign域名下的请求头中的Session-id值和请求体中的uid填到环境变量JLZY，格式:Session-id#uid，多账号用&分割

import os
import requests

# 从环境变量中获取账号信息
def get_account_info():
    jlzy_value = os.getenv("JLZY")
    if not jlzy_value:
        raise ValueError("环境变量 JLZY 未找到")
    
    accounts = []
    for account_str in jlzy_value.split("&"):
        if "#" in account_str:
            session_id, uid = account_str.split("#")
            accounts.append((session_id, uid))
        else:
            print(f"跳过格式错误的账号信息: {account_str}")
    
    return accounts

# 签到函数
def sign_in(session_id, uid):
    url = "https://user.fenxiao188.com/wap/891/api/apps/creditSign/index/sign"
    headers = {
        "Host": "user.fenxiao188.com",
        "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        "Shop-id": "891",
        "Session-id": session_id,
        "Inviter-id": "61907",
        "Client-type": "21",
        "Inviter-rid": "214",
        "Charset": "utf-8",
        "Referer": "https://servicewechat.com/wxe4b3b79fbdf167e7/3/page-frame.html",
        "Accept-Encoding": "gzip, deflate, br"
    }
    data = f"uid={uid}"
    
    try:
        response = requests.post(url, headers=headers, data=data)
        response.raise_for_status()  # 检查 HTTP 错误
        return response.json()  # 返回 JSON 格式的响应
    except Exception as e:
        return {"error": str(e)}

# 查询用户信息函数
def get_user_info(session_id):
    url = "https://user.fenxiao188.com/wap/891/api/member/index/user-info"
    headers = {
        "Host": "user.fenxiao188.com",
        "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        "Shop-id": "891",
        "Session-id": session_id,
        "Inviter-id": "0",
        "Client-type": "21",
        "Charset": "utf-8",
        "Accept-Encoding": "gzip, deflate, br"
    }
    
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()  # 检查 HTTP 错误
        return response.json()  # 返回 JSON 格式的响应
    except Exception as e:
        return {"error": str(e)}

def get_proclamation():
    primary_url = "https://raw.githubusercontent.com/Doraemon-6/Doraemon-ql/main/tl.json"
    backup_url = "https://tfapi.cn/TL/tl.json"
    
    try:
        response = requests.get(primary_url, timeout=10)
        if response.status_code == 200:
            print("📢 公告信息")
            print("=" * 45)
            print(response.text)
            print("=" * 45 + "\n")
            print("公告获取成功，开始执行任务...\n")
            return
    except requests.exceptions.RequestException as e:
        print(f"获取公告时发生错误: {e}, 尝试备用链接...")

    try:
        response = requests.get(backup_url, timeout=10)
        if response.status_code == 200:
            print("\n" + "=" * 14)
            print("📢 公告信息")
            print("=" * 45)
            print(response.text)
            print("=" * 45 + "\n")
            print("公告获取成功，开始执行任务...\n")
        else:
            print(f"⚠️ 获取公告失败，状态码: {response.status_code}")
    except requests.exceptions.RequestException as e:
        print(f"⚠️ 获取公告时发生错误: {e}, 可能是网络问题或链接无效。")

# 主函数
def main():
    accounts = get_account_info()
    if not accounts:
        print("没有找到有效的账号信息")
        return
    
    for session_id, uid in accounts:
        sign_result = sign_in(session_id, uid)
        user_info = get_user_info(session_id)
        user_data = user_info.get("data", {})
        
        nickname = user_data.get("nickname", "未知用户")
        level_name = user_data.get("level_name", "普通会员")
        credit = user_data.get("credit", 0)
        balance = user_data.get("balance", "0.00")
        
        # 构建通知内容
        if sign_result.get("error") == 0:
            sign_status = "签到成功"
        elif sign_result.get("error") == -1:
            sign_status = "重复签到"
        else:
            sign_status = f"签到失败：{sign_result.get('error', '')} - {sign_result.get('message', '')}"
        
        # 输出通知
        print("=" * 45)
        print(f"账号：{nickname}")
        print(f"签到状态：{sign_status}")
        print(f"当前等级：{level_name}")
        print(f"积分：{credit}")
        print(f"余额：{balance}\n")
        print("=" * 45)
if __name__ == "__main__":
    get_proclamation()
    main()
