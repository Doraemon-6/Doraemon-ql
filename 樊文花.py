#入口:微信小程序 樊文花会员中心
#抓包crm.fwh1988.cn中的token值填到环境变量FWH中，多账号用&分割

import os
import sys
import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://crm.fwh1988.cn/saas/action/apimanager/execmulti"
TIMEOUT = 10


class FWHelper:
    def __init__(self, token: str):
        self.token = token
        self.session = requests.Session()
        self.session.headers.update(
            {"content-type": "application/json;charset=UTF-8"}
        )

    def _call(self, account: str, method: str, key: str):
        params = {"token": self.token, "methods": method}
        try:
            resp = self.session.post(
                BASE_URL,
                params=params,
                json={"account_no": account},
                timeout=TIMEOUT,
            )
            resp.raise_for_status()
            data = resp.json()
            # token 过期
            if data.get("message") == "token信息无效":
                return {"_token_invalid": True}
            return data.get(key, {})
        except Exception as e:
            return {"_error": str(e)}

    def query_points(self, account: str):
        data = self._call(account, "rh_wx_customer_info_query",
                          "rh_wx_customer_info_query")
        if "_token_invalid" in data:
            return data
        if "_error" in data:
            return data
        phone = data["customer"]["CUSTOMER_NO"]
        masked = f"{phone[:3]}****{phone[-4:]}"
        points = float(data["customer"]["POLLEN_VALUE"])
        return {"masked": masked, "points": points}

    def signin(self, account: str):
        data = self._call(account, "wx_customer_signin_submit",
                          "wx_customer_signin_submit")
        if "_token_invalid" in data:
            return data
        if "_error" in data:
            return data
        if not data.get("success"):
            return {"_msg": data.get("message", "签到失败")}
        return {
            "gain": int(float(data["points"])),
            "total": int(float(data["totol_points"])),
        }


def main():
    token = os.getenv("FWH")
    if not token:
        sys.exit("❌ 请先设置环境变量 FWH")

    api = FWHelper(token)
    accounts = os.getenv("ACCOUNTS", "601").split("&")

    for acc in accounts:
        acc = acc.strip()
        # 1. 查询积分
        res = api.query_points(acc)
        if "_token_invalid" in res:
            print(f"❌ Token 已失效：{token}")
            break
        if "_error" in res:
            print(f"❌ 查询接口异常：{res['_error']}")
            continue
        masked = res["masked"]

        # 2. 签到
        res = api.signin(acc)
        if "_token_invalid" in res:
            print(f"❌ Token 已失效：{token}")
            break
        if "_msg" in res:
            print(f"账号 {masked} {res['_msg']}")
            continue
        print(f"账号 {masked} 签到成功")
        print(f"本次获得积分 {res['gain']}")
        print(f"当前积分 {res['total']}")
        print("-" * 30)

def get_proclamation():
    primary_url = "https://raw.githubusercontent.com/Doraemon-6/Doraemon-ql/main/tl.json"
    backup_url   = "https://tfapi.cn/TL/tl.json"

    for url in (primary_url, backup_url):
        try:
            r = requests.get(url, timeout=10)
            if r.status_code == 200:
                print("📢 公告信息")
                print("=" * 45)
                print(r.text)
                print("=" * 45 + "\n")
                return
        except Exception as e:
            continue
    print("⚠️ 获取公告失败，跳过公告直接执行签到...\n")
    

if __name__ == "__main__":
    get_proclamation()
    main()
