# A-Share Trend Desk · A 股盘后趋势突破交易台

[English](./README.md) | **简体中文**

一套面向中国 A 股趋势突破交易员的盘后分析与复盘 Web 应用。  
核心工作流遵循自上而下的实战交易纪律：**大盘定仓位 → 主线板块雷达 → 第二阶段结构突破与防追高 → 动态淘汰备选池**。

> **免责声明**：本项目仅作为个人量化研究与盘后复盘工具使用，所有分析结果与交易计划均不构成任何投资建议。

---

## 核心交易哲学与功能

拒绝空洞的“股评式废话”，所有判断、价位与仓位建议均由 **100% 确定性、可单测、可回溯的量价规则引擎** 计算，并附带原始证据链：

1. **大盘环境定仓位上限（`OFFENSIVE` / `ROTATION` / `DEFENSIVE`）**
   * 综合基准指数均线排列（`MA20 / MA60 / MA120`）、全市场涨跌家数广度、涨跌停情绪比及两市成交量能（较 20 日均量比）进行量化打分与定性。
   * 自动给出总仓位上限与单票上限；处于 **`DEFENSIVE`（防守空仓期）** 时强制将仓位上限归零、禁止新开仓并屏蔽观察池突破触发。
2. **主线板块雷达**
   * 基于 20 日相对强度（`RPS`）、20 日动量、量能扩张比（`5日/20日`）及板块内部站上 `MA20` 广度对行业进行横向排序，只聚焦有资金共识的主线方向。
3. **基础风控过滤、第二阶段趋势与防追高**
   * 硬性剔除 **北交所（`.BJ`）**、**ST / \*ST**、停牌股、上市不足 60 个交易日的次新股及日成交额低于 1 亿元的低流动性标的。
   * 要求个股处于第二阶段上升趋势（`收盘 > MA20 > MA60 >= MA120`）、高 RPS，并硬性过滤远离 `MA20` 超过 12% 的过热追高票。
   * 可插拔形态检测器：支持 **放量突破前高（`BREAKOUT_CONFIRMED`）**、**VCP 缩量紧致整理（`VCP_TIGHT_BASE`）** 与 **缩量回踩支撑（`PULLBACK_RETEST`）**。
4. **可执行的交易计划（以风险倒推仓位）**
   * 每只备选股强制输出：入场 `Pivot` 价、硬止损位、单笔风险幅度、按固定单笔账户风险（`1% / 止损幅度`）倒推并受大盘上限约束的建议仓位、移动止盈规则、失效条件与原始量价证据。
5. **跨日动态备选池与强淘汰状态机**
   * 备选池跨交易日自动演进，保持池子精炼不积压：
     * 活跃流转：`WATCHING`（观察待突破）→ `TRIGGERED`（突破触发）→ `ACTIVE`（趋势跟踪）
     * 自动淘汰归档：`DROPPED`（连续 5 个交易日未走出突破 / 跌破基底支撑 / 停牌）、`INVALIDATED`（假突破 / 触发硬止损）、`EXITED`（跌破移动止盈保护位或 `MA20` 趋势终结）。
6. **数据源新鲜度自检与一键检查更新**
   * 交易日列表缓存采用 **60 秒 TTL**，后端启动时自动检查 Data Hub `/health` 新鲜度并打印日志；前端顶部实时展示同步状态与延迟警告，支持一键「检查更新」。

---

## 项目架构

```text
a-share-trend-desk/
├── GLOSSARY.md                     # 纯领域词汇表（不含实现细节）
├── backend/
│   ├── pyproject.toml
│   ├── src/trend_desk/
│   │   ├── domain.py               # 不可变 Pydantic 领域模型与状态枚举
│   │   ├── config.py               # 显式策略参数配置（便于精细化调优）
│   │   ├── engine/                 # 纯函数核心策略引擎
│   │   │   ├── indicators.py       # SMA、ATR、横截面 RPS 指标
│   │   │   ├── regime.py           # 大盘环境定性与仓位纪律
│   │   │   ├── sectors.py          # 主线板块雷达排序
│   │   │   ├── setups.py           # 基础池过滤、可插拔形态检测与交易计划
│   │   │   ├── watchlist.py        # 跨日状态机与动态淘汰逻辑
│   │   │   └── memo.py             # 确定性盘后交易员备忘录
│   │   ├── providers/              # 数据源接缝（Seam）
│   │   │   ├── synthetic.py        # 内置 8 交易日多行情仿真数据集
│   │   │   └── vps_http.py         # 阿里云 VPS Data Hub 真实数据源适配器
│   │   ├── store/sqlite.py         # SQLite 盘后快照与交易员手记持久化
│   │   └── api.py                  # FastAPI 接口层与启动数据自检
│   └── tests/                      # 单元测试与端到端测试套件
└── frontend/
    └── src/
        ├── App.tsx                 # 4 大视图盘后交易台
        ├── components/KlineChart.tsx # 原生 SVG A 股 K 线图（含 MA20/MA60/Pivot/硬止损线）
        ├── api.ts & types.ts
        └── styles.css
```

---

## 快速开始

### 环境要求
* Python `>= 3.11` 与 [`uv`](https://docs.astral.sh/uv/)
* Node.js `>= 20` 与 `npm`

### 1. 启动后端（FastAPI，端口 `8010`）

**模式 A — 零配置本地仿真演练**（无需外部接口，开箱体验进攻/轮动/防守全流程）：
```bash
cd backend
uv sync --extra dev
.venv/bin/uvicorn trend_desk.api:app --host 0.0.0.0 --port 8010 --reload
```

**模式 B — 对接真实 A 股 Data Hub**：
通过环境变量配置地址与密钥（推荐写入 `~/.zshrc`，切勿硬编码进仓库）：
```bash
export MARKET_HUB_URL="http://<你的VPS地址>:8765"
export MARKET_HUB_API_KEY="<你的API密钥>"
```
随后使用相同的 `uvicorn` 命令启动后端，检测到 `MARKET_HUB_URL` 时会自动切换为真实数据源。

### 2. 启动前端（Vite，端口 `5173`）
```bash
cd frontend
npm install
npm run dev
```
在浏览器打开 `http://localhost:5173`。

---

## Docker 一键部署（阿里云 VPS 远程看盘）

> 完整生产部署与运维手册（含 **Ubuntu 原生 `systemd` 部署**、**Cloudflare Tunnel 零端口公网 HTTPS**、**公开免密只读模式**与**每日盘后定时跑批**），请参阅 [docs/DEPLOYMENT.md](./docs/DEPLOYMENT.md)。

项目内置多阶段 [Dockerfile](./Dockerfile) 与 [docker-compose.yml](./docker-compose.yml)，单容器同时托管前端页面与 FastAPI 接口（监听 `8010` 端口）。**无需域名、无需备案、无需额外配置 Nginx**，通过 Tailscale 直接访问 `http://<你的Tailscale_IP>:8010` 即可在电脑/手机安全查看：

```bash
git clone https://github.com/jerryhejh09/a-share-trend-desk.git
cd a-share-trend-desk
cp .env.example .env
# 编辑 .env，填入 MARKET_HUB_URL（同机可填 http://host.docker.internal:8765）和 MARKET_HUB_API_KEY
docker compose up -d --build
```

盘后复盘库与交易员手记会持久化保存在宿主机 `./data/trend_desk.db`。

### 公开展示模式 + Cloudflare Tunnel（免开公网端口、免登录看盘）
如果你希望任何人打开链接就能免密看盘，但防止路人篡改手记或恶意触发重算：
1. 在 `.env` 中设置 `TREND_DESK_ADMIN_TOKEN=<你的管理员口令>`（所有查看接口 100% 公开免密，仅重算与写手记需要口令）；
2. 在 `.env` 中填入 `CLOUDFLARE_TUNNEL_TOKEN`，启用内建的 `cloudflared` 隧道容器：
```bash
docker compose --profile tunnel up -d --build
```

---

## 主要 API 接口

| 接口路径 | 方法 | 说明 |
| :--- | :---: | :--- |
| `/api/health` | `GET` | 后端存活检查 |
| `/api/data-status` | `GET` | 查询上游数据最新日期、同步状态与延迟警告 |
| `/api/data-status/refresh` | `POST` | 清除本地缓存并重新拉取最新交易日列表 |
| `/api/sessions` | `GET` | 获取最近可运行的交易日列表 |
| `/api/sessions/{trade_date}/run` | `POST` | 运行指定交易日盘后分析并落库 |
| `/api/sessions/run-all` | `POST` | 按时间顺序推演全部近期交易日 |
| `/api/briefings` / `/api/briefings/{trade_date}` | `GET` | 获取历史简报列表或单日完整盘后报告 |
| `/api/stocks/{symbol}/bars?trade_date=...` | `GET` | 获取个股日线 K 线与 `MA20` / `MA60` 数据 |
| `/api/notes` / `/api/notes/{trade_date}` | `POST` / `GET` | 保存与查询当日大盘或单股交易员手记 |

---

## 测试与构建验证

```bash
# 后端单元测试与端到端测试
cd backend
.venv/bin/pytest -v

# 前端 TypeScript 类型检查与生产构建
cd ../frontend
npm run build
```
