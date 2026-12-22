# Doraemon脚本库
原仓库:https://github.com/3288588344/toulu.git

公众号:哆啦a梦的藏宝箱

Tg群https://t.me/Doraemon_ql


个人自用的脚本集合库，用来放签到、自动化一类的日常任务。脚本以 **Python** 和 **JavaScript** 两种语言为主，一个脚本解决一件事，不依赖面板改造，拷进脚本目录就能跑。

---

## 目录

- [仓库定位](#仓库定位)
- [目录结构](#目录结构)
- [运行环境](#运行环境)
- [启动方式](#启动方式)
- [脚本清单](#脚本清单)
- [环境变量约定](#环境变量约定)
- [新增脚本约定](#新增脚本约定)
- [版本与更新](#版本与更新)
- [定时规则示例](#定时规则示例)
- [常见问题](#常见问题)
- [免责声明](#免责声明)

---

## 仓库定位

- **只放脚本**：不放面板配置、不放依赖包、不放日志。
- **单文件可用**：每个脚本都能独立运行，不互相 import，删掉一个不影响其他。
- **两种语言**：Python 优先（生态好、日志排版方便），轻量任务用 JS（青龙自带 Node 环境）。
- **自更新可选**：脚本可以读取仓库里的自身版本，实现「改了仓库，面板下次跑自动更新」。
- **凭据不入库**：token、密码、Cookie等 一律走青龙的环境变量，仓库里只有代码。

---

## 目录结构

```
doraemon-ql/
├── README.md               # 本文件，说明整个仓库
├── version.json            # 版本清单，脚本自更新时读它
├── 51加白.py                 # Python 脚本
├── Babycare.py             # Python 脚本
├── breo.py                 # Python 脚本
├── dtb_renwu.py            # 新用户 0.3+积分任务
├── fxs_renwu.py            # 每日任务
├── hzlt.py                 # Python 脚本
├── KSOEUR.py               # Python 脚本
├── mstgfqjd_qiandao.py     # Python 脚本
├── smhy_renwu.py           # 点赞、分享、发帖、评论
├── STOKKE.PY               # Python 脚本
├── wps.py                  # Python 脚本
├── yixingshudao.py         # 小程序每日签到
├── zrt_hyzx_qiandao.py     # 每日签到
├── 一点万象.py                 # Python 脚本
├── 万家乐.py                  # Python 脚本
├── 叭卦优选.py                 # Python 脚本
├── 家乐烧烤.py                 # Python 脚本
├── 小包包.py                  # Python 脚本
├── 小天鹅.py                  # Python 脚本
├── 小米.py                   # Python 脚本
├── 朴朴.py                   # Python 脚本
├── 樊文花.py                  # Python 脚本
├── 聚联众悦.py                 # Python 脚本
├── 茄皇新.py                  # Python 脚本
├── 蓝式宠物.py                 # Python 脚本
├── 金徽酒会员.py                # Python 脚本
├── 飞蚂蚁旧衣回收.py              # Python 脚本
├── 飞鹤·北纬 47 度好物（原星妈优选）.py  # Python 脚本
└── requirements.txt        # 可选，Python 第三方依赖
```

约定：

- 脚本平铺在根目录，文件名用小写字母 + 下划线，**不带版本号**（版本写在脚本内部）。
- 文件名一旦发布就不要再改，自更新地址、青龙任务命令都按文件名写死。
- 如果脚本变多，可以按用途分子目录（如 `checkin/`、`tools/`），此时青龙任务命令要带上目录：`task checkin/xxx.py`。
- 一个脚本一个文件，不建公共模块目录；确实需要复用时，把公共部分复制进各脚本，保证单文件可跑。

---

## 运行环境

| 语言 | 运行器 | 说明 |
|---|---|---|
| Python | `python3` | 青龙镜像自带；优先只用标准库，必须用第三方库时在 `requirements.txt` 里声明 |
| JavaScript | `node` | 青龙镜像自带；可直接用 `require` 加载青龙内置的 `sendNotify.js` |

通用要求：

- 容器时区与宿主机一致（CST），脚本按本地时间打印和判断日期。
- 能访问外网，用于请求目标接口和拉取更新。
- 输出走标准输出（`print` / `console.log`），青龙会原样收进任务日志，**不要写本地日志文件**。
- 需要通知时调用青龙自带的 `notify.py`（Python）或 `sendNotify.js`（JS），没装就静默跳过，不能让通知失败影响主流程。

---

## 启动方式

脚本支持以下几种启动途径，结果一致：

| 场景 | Python | JavaScript |
|---|---|---|
| 青龙定时任务 | `task xxx.py` | `task xxx.js` |
| 青龙手动执行 | 任务列表点「运行」 | 同上 |
| 青龙带参数 | `task xxx.py --check` | `task xxx.js --check` |
| 容器内直接跑 | `docker exec qinglong python3 /ql/data/scripts/xxx.py` | `docker exec qinglong node /ql/data/scripts/xxx.js` |
| 本地调试 | `python3 xxx.py` | `node xxx.js` |
| 子目录脚本 | `task 目录/xxx.py` | `task 目录/xxx.js` |

本地调试时环境变量自己设：

```powershell
# PowerShell
$env:TOKEN = '你的令牌'
python xxx.py
```

```bash
# Linux / macOS
export TOKEN='你的令牌'
python3 xxx.py
```

脚本统一支持的命令行参数：

| 参数 | 作用 |
|---|---|
| 无参数 | 正常执行任务（若启用了自更新，会先检查版本） |
| `--check` | 只检查更新，不执行任务 |
| `--update` / `-u` | 检查并更新自身 |
| `--force` | 配合 `--update`，版本号相同也强制覆盖 |

---

## 脚本清单

| 脚本 | 语言 | 用途 | 需要的环境变量 |
|---|---|---|---|
| `yixingshudao.py` | Python | 小程序每日签到 | `SDJTSJF_TOKEN` |
| `51加白.py` | Python | 待补充 | `BMD51` |
| `Babycare.py` | Python | 待补充 | `BABYCARE` |
| `breo.py` | Python | 待补充 | `BREO` |
| `hzlt.py` | Python | 待补充 | `HZLT_DEBUG` |
| `KSOEUR.py` | Python | 待补充 | `KSOEUR` |
| `mstgfqjd_qiandao.py` | Python | 待补充 | `MSTGFQJD_LINGPAI` |
| `STOKKE.PY` | Python | 待补充 | `STOKKE` |
| `wps.py` | Python | 待补充 | `WPS_DEBUG、WPS_CLEAR` |
| `一点万象.py` | Python | 待补充 | 无 |
| `万家乐.py` | Python | 待补充 | `WJL` |
| `叭卦优选.py` | Python | 待补充 | `BGYX` |
| `家乐烧烤.py` | Python | 待补充 | `JLSK` |
| `小包包.py` | Python | 待补充 | `XXBMM` |
| `小天鹅.py` | Python | 待补充 | `XTE` |
| `小米.py` | Python | 待补充 | `MILOTTERY_DEBUG、MILOTTERY_DATA` |
| `朴朴.py` | Python | 待补充 | 无 |
| `樊文花.py` | Python | 待补充 | `FWH、ACCOUNTS` |
| `聚联众悦.py` | Python | 待补充 | `JLZY` |
| `茄皇新.py` | Python | 待补充 | 无 |
| `蓝式宠物.py` | Python | 待补充 | `LSCW` |
| `金徽酒会员.py` | Python | 待补充 | 无 |
| `飞蚂蚁旧衣回收.py` | Python | 待补充 | `FMYHS` |
| `飞鹤·北纬 47 度好物（原星妈优选）.py` | Python | 待补充 | 无 |
| `zrt_hyzx_qiandao.py` | Python | 每日签到 | `ZRT_HYZX_TOKEN` |
| `smhy_renwu.py` | Python | 点赞、分享、发帖、评论 | `SEMIR_UNION_ID或者SEMIR_TOKEN` |
| `dtb_renwu.py` | Python | 新用户 0.3+积分任务 | `DTB_TOKEN` |
| `fxs_renwu.py` | Python | 每日任务 | `FXS_CONFIG` |

> 新增脚本时同步更新这张表，方便在面板里对照。

---

## 环境变量约定

统一在青龙面板「环境变量」里配置，命名遵循以下习惯：

| 约定 | 示例 | 说明 |
|---|---|---|
| 前缀区分脚本 | `SDJTSJF_TOKEN` | 每个脚本用自己的前缀，避免不同脚本同名变量冲突 |
| 多账号分隔 | `token1@token2#token3` | `@` 和 `#` 都视为分隔符，脚本内去重保序 |
| 随机延迟 | `SDJ_DELAY_MIN` / `SDJ_DELAY_MAX` | 多账号之间随机等待，模拟人工操作 |
| 超时 | `SDJ_TIMEOUT` | 单次请求超时秒数 |
| 输出宽度 | `SDJ_WIDTH` | 手机看日志时设 `40` 之类的小值，脚本自适应排版 |
| 更新源覆盖 | `SDJ_RAW_URL` | 临时把更新源指向别处，用于调试 |

原则：

- 必填变量只有账号凭据一个，其余都有合理默认值，不配置也能跑。
- 脚本读取变量时统一 `strip()` 并容错，变量缺失时给出明确报错，而不是抛异常堆栈。
- 所有凭据只从环境变量读，代码里不留任何明文。

---

## 新增脚本约定

1. 新建文件，文件名小写下划线，比如 `demo_checkin.py`。
2. 文件头写一段 docstring，说明用途、接口、需要的环境变量。
3. 定义版本号常量：Python 用 `__version__ = '1.0.0'`，JS 用 `const version = '1.0.0'`。
4. 主流程包在入口判断里：Python 用 `if __name__ == '__main__':`，JS 直接调用 `main()`。
5. 环境变量缺失、令牌失效、接口异常都要输出人话提示，并以非零退出码结束。
6. 需要通知就调用青龙内置通知模块，失败只打印警告。
7. 需要自更新的脚本，在 `version.json` 里登记版本与下载地址；同时更新 README 的[脚本清单](#脚本清单)。
8. 文件头「环境变量」说明必须按「变量名 必填/可选。用途」格式列出每个环境变量，必填项写「必填」、有默认值的可选项写「可选」（例如：MSTGFQJD_LINGPAI 必填。签到令牌；MSTGFQJD_CHAOSHI 可选。请求超时，默认 20）；应用会据此自动提取「需要的环境变量」并写入脚本清单。

---

## 版本与更新

远程自动检测更新版本

---

## 定时规则示例

青龙的定时规则是 5 段标准 cron：`分 时 日 月 周`。

| 规则 | 含义 |
|---|---|
| `10 8 * * *` | 每天 08:10 |
| `0 9 * * 1-5` | 工作日 09:00 |
| `30 7,19 * * *` | 每天 07:30 和 19:30 |
| `0 */6 * * *` | 每 6 小时 |

建议：

- 签到类任务固定在早上，避开整点（整点容易撞上接口高峰）。
- 幂等接口可以一天多跑几次兜底，不幂等的任务不要重复调度。
- 多个账号的脚本自己控制间隔，不需要建多条任务。

---

## 常见问题

**任务显示成功但什么都没做**
检查任务命令是否带对文件名，以及环境变量是否建在「环境变量」页而不是任务里。

**提示找不到模块**
青龙镜像缺依赖。Python 把依赖写进 `requirements.txt` 并在面板「依赖管理」里安装；JS 缺包时先在容器里 `npm i`。

**日志里中文乱码**
终端宽度导致的排版问题，设 `SDJ_WIDTH=40` 之类的小值，脚本会自动降级成竖排。

**刚改完仓库，跑 `--check` 还说最新**
`raw.githubusercontent.com` 有 CDN 缓存，等几分钟再试；同时确认 `version.json` 里的 `version` 已经改过。

**提示「版本对不上」**
`version.json` 的 `version` 和脚本里的 `__version__` 不一致。这是保护机制，把两处改成同一个版本号再提交。

**脚本把自己更新坏了**
每次覆盖前都会留一份 `.bak`，容器内用 `docker exec qinglong ls /ql/data/scripts/` 找到后改回来即可。

---

## 免责声明

- 本仓库仅供个人学习与自用，脚本会以你配置的凭据发起真实请求，后果自负。
- 不保证目标接口长期稳定，接口变更后脚本可能失效，需要自行适配。
- 请勿将token、Cookie、等账号数据提交到公开仓库。
