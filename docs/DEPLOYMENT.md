# Deployment & Operations Guide · 部署与运维手册

本文档记录 **A-Share Trend Desk** 在 Linux VPS（Ubuntu）上的完整生产部署方案，覆盖：
1. **单进程托管**：FastAPI 同时提供 `/api/*` 接口与编译后的 React 前端 SPA，无需额外配置 Nginx；
2. **公网零端口暴露**：通过 **Cloudflare Tunnel (`cloudflared`)** 将本机 `127.0.0.1:8010` 映射为永久公网 HTTPS 域名，免开安全组入站端口、免备案；
3. **公开只读保护**：配置 `TREND_DESK_ADMIN_TOKEN` 后，所有 `GET` 看盘接口 100% 免密公开，仅重算与保存手记等写操作需要管理员口令。

> **安全提示**：本文档所有 IP、密钥、Token 均使用占位符。切勿将真实的 `.env`、API Key、管理员口令或 Tunnel Token 提交到 Git 仓库。

---

## 架构总览

```text
Public HTTPS (https://<your-subdomain>.<your-domain>)
        │
        ▼ (QUIC Encrypted Tunnel, zero inbound ports opened on VPS)
  cloudflared.service (systemd)
        │
        ▼ http://127.0.0.1:8010
  a-share-trend-desk.service (FastAPI + Static SPA + SQLite)
        │
        ├── Local SQLite (/opt/a-share-trend-desk/data/trend_desk.db)
        └── Upstream Data Hub (http://127.0.0.1:8765 via X-API-Key)
```

---

## 方式一：Ubuntu 原生 `systemd` 部署（推荐，轻量且避开 Docker 拉镜像超时）

### 1. 本地构建前端并打包上传
在本地开发机执行（VPS 无需安装 Node.js）：
```bash
# 1) 构建前端生产静态包
cd frontend
npm install
npm run build
cd ..

# 2) 打包干净的项目与 frontend/dist（排除本地 venv、node_modules、数据库）
tar -czf /tmp/a-share-trend-desk.tar.gz \
  --exclude='backend/.venv' \
  --exclude='backend/data' \
  --exclude='backend/.pytest_cache' \
  --exclude='**/__pycache__' \
  --exclude='frontend/node_modules' \
  --exclude='.git' .

# 3) 上传到 VPS
scp /tmp/a-share-trend-desk.tar.gz root@<YOUR_VPS_IP>:/tmp/
```

### 2. 在 VPS 解压并安装 Python 依赖
登录 VPS 后执行：
```bash
mkdir -p /opt/a-share-trend-desk/data
tar -xzf /tmp/a-share-trend-desk.tar.gz -C /opt/a-share-trend-desk
rm -f /tmp/a-share-trend-desk.tar.gz

python3 -m venv /opt/a-share-trend-desk/backend/.venv
/opt/a-share-trend-desk/backend/.venv/bin/pip install \
  fastapi uvicorn pydantic httpx \
  -i https://mirrors.aliyun.com/pypi/simple/
```

### 3. 创建生产环境变量 `/opt/a-share-trend-desk/.env`
生成随机高强度管理员口令并写入 `.env`：
```bash
ADMIN_TOKEN=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))")
echo "Save this ADMIN_TOKEN safely: ${ADMIN_TOKEN}"

cat > /opt/a-share-trend-desk/.env <<EOF
MARKET_HUB_URL=http://127.0.0.1:8765
MARKET_HUB_API_KEY=<YOUR_MARKET_HUB_API_KEY>
TREND_DESK_ADMIN_TOKEN=${ADMIN_TOKEN}
TREND_DESK_DB_PATH=/opt/a-share-trend-desk/data/trend_desk.db
TREND_DESK_STATIC_DIR=/opt/a-share-trend-desk/frontend/dist
EOF

chmod 600 /opt/a-share-trend-desk/.env
```
* **说明**：
  * 如果不需要公开只读保护（例如仅 Tailscale 内网自用），可将 `TREND_DESK_ADMIN_TOKEN` 留空。
  * 如果 Data Hub 不在同一台机器，将 `MARKET_HUB_URL` 改为对应的 Tailscale IP 或内网地址。

### 4. 注册 `systemd` 常驻服务
```bash
cat > /etc/systemd/system/a-share-trend-desk.service <<'EOF'
[Unit]
Description=A-Share Trend Desk Post-Market Web App
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/a-share-trend-desk/backend
EnvironmentFile=/opt/a-share-trend-desk/.env
Environment="PYTHONPATH=/opt/a-share-trend-desk/backend/src"
ExecStart=/opt/a-share-trend-desk/backend/.venv/bin/uvicorn trend_desk.api:app --host 0.0.0.0 --port 8010
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now a-share-trend-desk
systemctl status a-share-trend-desk --no-pager
```

---

## 方式二：Docker Compose 单容器部署

如果 VPS 已安装 Docker 与 Docker Compose，可直接用仓库根目录的 [Dockerfile](../Dockerfile) 与 [docker-compose.yml](../docker-compose.yml)：
```bash
git clone https://github.com/jerryhejh09/a-share-trend-desk.git
cd a-share-trend-desk
cp .env.example .env
# 编辑 .env 填入 MARKET_HUB_URL / MARKET_HUB_API_KEY / TREND_DESK_ADMIN_TOKEN

# 仅启动应用（8010 端口）
docker compose up -d --build

# 同时启用内置 cloudflared 容器（需在 .env 填入 CLOUDFLARE_TUNNEL_TOKEN）
docker compose --profile tunnel up -d --build
```

---

## 配置 Cloudflare Tunnel（零端口公开 HTTPS）

### 1. 在 Cloudflare Zero Trust 后台创建隧道与路由
1. 登录 `https://one.dash.cloudflare.com` → **Networks → Tunnels → Create a tunnel → Cloudflared**，命名隧道（例如 `aliyun-stock`）。
2. 在隧道配置页中：
   * 复制安装命令里以 `eyJ...` 开头的 **Tunnel Token**；
   * 点击 **`+ Add route`**（或 **Published application routes / Public Hostname**），添加公开域名：
     * **Subdomain**：例如 `a-dashboard`
     * **Domain**：选择你在 Cloudflare 托管的域名
     * **Service Type**：`HTTP`
     * **URL**：`127.0.0.1:8010`
   * 保存路由。

### 2. 在 Ubuntu VPS 安装并注册 `cloudflared` 服务
```bash
mkdir -p --mode=0755 /usr/share/keyrings
curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" \
  > /etc/apt/sources.list.d/cloudflared.list

apt-get update
apt-get install -y cloudflared

# 安装并启动开机自启服务
cloudflared service install <YOUR_CLOUDFLARE_TUNNEL_TOKEN>
systemctl is-active cloudflared
journalctl -u cloudflared -n 15 --no-pager
```
日志中出现 `Registered tunnel connection ... protocol=quic` 即表示隧道已就绪，Cloudflare 后台状态会变为绿色 **Healthy**。

---

## 公开只读保护与每日自动跑批

### 公开免密看盘 vs 管理员解锁
* 访客直接打开 `https://<your-subdomain>.<your-domain>`，无需密码即可查看所有盘后报告、主线板块、备选股票池、K 线交易计划与复盘手记；
* 写操作接口（`POST /api/sessions/*/run`、`POST /api/sessions/run-all`、`POST /api/notes`、`POST /api/data-status/refresh`）受 `X-Admin-Token` 保护，未授权请求返回 `HTTP 401`；
* 管理员点击页面右上角 **「管理员」** 输入 `TREND_DESK_ADMIN_TOKEN` 即可在浏览器本地解锁（支持一键「锁定只读」）。

### 可选：配置每日盘后定时自动跑批（Cron）
如果希望每个工作日收盘且 Data Hub 同步完成后自动生成当日报告，可在 VPS 上通过 `crontab -e` 添加（例如工作日 15:50 自动执行）：
```cron
50 15 * * 1-5 /bin/bash -lc 'TOKEN=$(grep "^TREND_DESK_ADMIN_TOKEN=" /opt/a-share-trend-desk/.env | cut -d= -f2-); LATEST=$(curl -s http://127.0.0.1:8010/api/sessions | python3 -c "import sys,json; print(json.load(sys.stdin)[\"sessions\"][-1])"); curl -s -X POST -H "X-Admin-Token: $TOKEN" "http://127.0.0.1:8010/api/sessions/${LATEST}/run" >> /var/log/trend-desk-cron.log 2>&1'
```

---

## 上线端到端自检清单

部署或更新后，按顺序核验以下 5 项：
```bash
# 1. 服务状态
systemctl is-active a-share-trend-desk cloudflared

# 2. 前端静态页与健康检查
curl -s -o /dev/null -w "GET / -> %{http_code}\n" https://<your-domain>/
curl -s https://<your-domain>/api/health

# 3. 公开只读保护是否生效（应返回 read_only_protected: true 且无 Token POST 返回 401）
curl -s https://<your-domain>/api/auth/mode
curl -s -X POST -o /dev/null -w "Unauth POST -> %{http_code}\n" https://<your-domain>/api/data-status/refresh

# 4. 上游 Data Hub 连通性与数据新鲜度
curl -s https://<your-domain>/api/data-status

# 5. 查看实时日志（排障用）
journalctl -u a-share-trend-desk -n 50 --no-pager
journalctl -u cloudflared -n 30 --no-pager
```

---

## 日常更新流程

代码更新后，本地重新构建前端并打包上传覆盖，然后重启服务（SQLite 数据库位于 `/opt/a-share-trend-desk/data/`，不会丢失）：
```bash
# 本地打包上传后，在 VPS 执行：
tar -xzf /tmp/a-share-trend-desk.tar.gz -C /opt/a-share-trend-desk
rm -f /tmp/a-share-trend-desk.tar.gz
systemctl restart a-share-trend-desk
```
