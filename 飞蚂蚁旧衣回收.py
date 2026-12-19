#微信小程序飞蚂蚁旧衣回收
#抓包任意域名下的token
#环境变量名FMYHS
#多账号用&分割

import asyncio
import os
import random
import time
import json
import requests
import aiohttp

# 全局配置
TOKEN_DELIMITER = '&'
FMYHS_ENV = os.environ.get('FMYHS', '')
HEADERS = {
    'content-type': 'application/json;charset=utf-8',
    'sec-fetch-site': 'cross-site',
    'sec-fetch-mode': 'cors',
    'sec-fetch-dest': 'empty',
    'accept-language': 'zh-CN,zh;q=0.9'
}

URLS = {
    'BASE_URL': 'https://openapp.fmy90.com',
    'UA_API_URL': 'http://ck.tfapi.cn/ua.php',
    'ANNOUNCE_PRIMARY_URL': 'https://raw.githubusercontent.com/Doraemon-6/Doraemon-ql/main/tl.json',
    'ANNOUNCE_BACKUP_URL': 'https://tfapi.cn/TL/tl.json',
}

VERSION = 'V2.00.01'
PLATFORM_KEY = 'F2EE24892FBF66F0AFF8C0EB532A9394'
COMMON_PAYLOAD = {
    'version': VERSION,
    'platformKey': PLATFORM_KEY,
    'mini_scene': 1356,
    'partner_ext_infos': ''
}

async def fetch_random_user_agent():
    """获取随机用户代理"""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(URLS['UA_API_URL']) as response:
                data = await response.json()
                return data.get('user_agent', '')
    except Exception as e:
        print(f"获取 User-Agent 失败：{e}")
        return ''

def get_authorized_headers(token):
    """生成带有授权信息的请求头"""
    headers = HEADERS.copy()
    headers['Authorization'] = f'Bearer {token}'
    return headers

async def get_common_payload():
    """获取公共请求参数"""
    return COMMON_PAYLOAD.copy()

async def send_request(url, method, headers, data=None, params=None):
    """通用网络请求函数"""
    async with aiohttp.ClientSession() as session:
        if method == 'post':
            async with session.post(url, headers=headers, json=data, params=params) as response:
                return await response.json()
        else:
            async with session.get(url, headers=headers, params=params) as response:
                return await response.json()

async def display_announcement():
    """显示公告信息"""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(URLS['ANNOUNCE_PRIMARY_URL'], timeout=10) as response:
                if response.status == 200:
                    print("\n📢 公告信息")
                    print("=" * 45)
                    print(await response.text())
                    print("=" * 45 + "\n")
                    print("公告获取成功，开始执行任务...\n")
                    return
    except Exception as e:
        print(f"获取公告时发生错误: {e}, 尝试备用链接...")

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(URLS['ANNOUNCE_BACKUP_URL'], timeout=10) as response:
                if response.status == 200:
                    print("\n" + "=" * 50)
                    print("📢 公告信息")
                    print("=" * 45)
                    print(await response.text())
                    print("=" * 45 + "\n")
                    print("公告获取成功，开始执行任务...\n")
                else:
                    print(f"⚠️ 获取公告失败，状态码: {response.status}")
    except Exception as e:
        print(f"⚠️ 获取公告时发生错误: {e}, 可能是网络问题或链接无效。")

async def sign(headers):
    """执行签到操作"""
    payload = await get_common_payload()
    response = await send_request(
        f"{URLS['BASE_URL']}/sign/new/do",
        'post',
        headers=headers,
        data=payload
    )
    if response.get('code') != 200:
        print(f"签到失败：{response.get('message')}")
    else:
        print("签到成功")

async def get_continua_days(headers):
    """获取连续签到天数"""
    payload = await get_common_payload()
    response = await send_request(
        f"{URLS['BASE_URL']}/shop/get-sign-bean-task-nav",
        'get',
        headers=headers,
        params=payload
    )
    if response.get('code') != 200:
        print(f"获取连续签到天数失败：{response.get('message')}")
    else:
        print(f"已连续签到：{response.get('data', {}).get('sign_data', {}).get('continuaDays', 0)}天")

async def get_points(headers):
    """获取积分信息"""
    total_count, use_total_count = 0, 0
    payload = await get_common_payload()

    # 获取总积分
    response = await send_request(
        f"{URLS['BASE_URL']}/user/new/beans/info?type=1",
        'get',
        headers=headers,
        params=payload
    )
    if response.get('code') == 200:
        total_count = response.get('data', {}).get('totalCount', 0)
    await asyncio.sleep(random.uniform(1, 2))

    # 获取已使用积分
    response = await send_request(
        f"{URLS['BASE_URL']}/user/new/beans/info?type=2",
        'get',
        headers=headers,
        params=payload
    )
    if response.get('code') == 200:
        use_total_count = response.get('data', {}).get('totalCount', 0)
        current_bean = total_count - use_total_count
        print(f"已获取：{total_count}环保豆")
        print(f"已使用：{use_total_count}环保豆")
        print(f"当前剩余：{current_bean}环保豆")
    else:
        print(f"获取环保豆失败：{response.get('message')}")

async def exchange(headers):
    """执行步数兑换"""
    for i in range(1, 4):
        print(f"第{i}次步数兑换...")
        await asyncio.sleep(random.uniform(1, 2))
        payload = await get_common_payload()
        payload.update({
            'steps': random.randint(1500, 3200)
        })
        response = await send_request(
            f"{URLS['BASE_URL']}/step/exchange",
            'post',
            headers=headers,
            data=payload
        )
        if response.get('code') != 200 or response.get('message') != '兑换成功':
            print(f"步数兑换失败：{response.get('message')}")
            break
        print("步数兑换成功！")

async def draw(headers):
    """执行抽奖"""
    await get_points(headers)
    await asyncio.sleep(random.uniform(1, 2))
    payload = await get_common_payload()
    payload.update({
        'active_id': '1'
    })
    response = await send_request(
        f"{URLS['BASE_URL']}/active/turntable/go",
        'post',
        headers=headers,
        data=payload
    )
    if response.get('code') != 200:
        print(f"抽奖失败：{response.get('message')}")
    else:
        print(f"抽奖成功，获得【{response.get('data', {}).get('prizeName', '')}】")

async def bet_sign(headers):
    """执行早起打卡"""
    payload = await get_common_payload()
    payload.update({
        'active_id': '1'
    })
    response = await send_request(
        f"{URLS['BASE_URL']}/active/pool/sign",
        'post',
        headers=headers,
        data=payload
    )
    if response.get('code') != 200:
        print(f"早起打卡失败：{response.get('message')}")
    else:
        print(f"早起打卡成功：{response.get('message')}")

async def bet(headers):
    """执行早起报名"""
    payload = await get_common_payload()
    payload.update({
        'active_id': '1'
    })
    response = await send_request(
        f"{URLS['BASE_URL']}/active/pool/bet",
        'post',
        headers=headers,
        data=payload
    )
    if response.get('code') != 200:
        print(f"早起报名失败：{response.get('message')}")
    else:
        print(f"早起报名成功，{response.get('message')}")

async def process_account(token, index):
    """处理单个账号的任务"""
    headers = get_authorized_headers(token)
    ua = await fetch_random_user_agent()
    if ua:
        headers['User-Agent'] = ua

    print(f"\n===== 正在处理【第{index}个】账号 =====")
    await bet_sign(headers)
    await asyncio.sleep(random.uniform(1, 2))
    await sign(headers)
    await asyncio.sleep(random.uniform(1, 2))
    await get_continua_days(headers)
    await asyncio.sleep(random.uniform(1, 2))
    await get_points(headers)
    await asyncio.sleep(random.uniform(1, 2))
    await exchange(headers)
    await asyncio.sleep(random.uniform(1, 2))
    await draw(headers)
    await asyncio.sleep(random.uniform(1, 2))
    await bet(headers)
    await asyncio.sleep(random.uniform(2, 2.5))
    print(f"===== 【第{index}个】账号处理完成 =====")

async def main():
    """主执行函数"""
    print("===== 开始执行飞蚂蚁旧衣回收任务 =====")
    await display_announcement()

    tokens = FMYHS_ENV.split(TOKEN_DELIMITER) if FMYHS_ENV else []
    if not tokens:
        print("未找到 FMYHS 环境变量，请确保已正确设置。")
        return

    tasks = [process_account(token, idx + 1) for idx, token in enumerate(tokens)]
    await asyncio.gather(*tasks)
    print("\n===== 所有账号任务执行完成 =====")

if __name__ == "__main__":
    asyncio.run(main())
