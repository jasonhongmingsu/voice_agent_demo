# Voice Agent 部署关键文件与运行说明

本文档用于把 Voice Agent 部署到本机 Docker 或任意支持 Docker、HTTPS 和 WebSocket 的云平台。部署包不包含真实 API Key、登录密码、公司提示词、聊天记录或日志，这些内容必须在运行时单独配置。

## 1. 部署包

部署 ZIP 使用对应 Git 提交的短哈希命名：

```text
dist/voice-agent-deploy-<commit>.zip
```

解压后应看到 `Dockerfile`、`.env.example`、`pyproject.toml`、`src/`、`web/` 和 `prompts/` 等文件。`render.yaml` 只是 Render 的可选示例，使用其他平台时可以忽略。

## 2. 关键文件

| 文件或目录 | 用途 | 是否包含敏感信息 |
|---|---|---|
| `Dockerfile` | 构建 Python 3.12 容器并启动 Web 服务 | 否 |
| `.dockerignore` | 防止密钥、数据库、日志和缓存进入镜像 | 否 |
| `.env.example` | 环境变量模板，只能保留占位值 | 否 |
| `pyproject.toml` | Python 依赖、版本约束和启动命令 | 否 |
| `src/voice_agent/` | Agent、Realtime、工具、登录、记录和计费后端 | 否 |
| `web/` | 登录页和语音测试前端 | 否 |
| `prompts/company_agent.example.txt` | 可公开的示例提示词 | 否 |
| `prompts/company_agent.txt` | 本地真实 Agent 提示词 | 是，已被 Git 忽略 |
| `.env`、`.env.auth` | 本地 API Key、账号密码和 Cookie 密钥 | 是，已被 Git 忽略 |
| `data/conversations.sqlite3` | 本地会话、工具和用量记录 | 是，已被 Git 忽略 |
| `render.yaml` | 可选的 Render Oregon 部署示例 | 否 |

## 3. 必填环境变量

部署平台应使用 Secret 或 Environment Variables 注入以下内容，不能写进 Dockerfile、前端 JavaScript 或 Git：

```dotenv
OPENAI_API_KEY=真实OpenAI API Key

WEB_USERNAME=公网登录账号
WEB_PASSWORD=至少12位的强密码
WEB_SESSION_SECRET=至少32位的随机字符串
WEB_SESSION_TTL_SECONDS=43200
WEB_COOKIE_SECURE=true

OPENAI_REALTIME_MODEL=gpt-realtime-2.1
OPENAI_REALTIME_VOICE=ash
TOOL_PROFILE=optimized

AGENT_PROMPT_FILE=/var/data/company_agent.txt
AGENT_PROMPT_TEXT=完整的Agent主提示词

CONVERSATION_DB_PATH=/var/data/conversations.sqlite3
REALTIME_LOG_DIR=/var/data/logs
REALTIME_TRACING_DISABLED=true
```

生成 `WEB_SESSION_SECRET`：

```bash
openssl rand -hex 32
```

### 模型环境变量与前端选择

`OPENAI_REALTIME_MODEL` 只是页面初始默认值和后端兜底值，不会锁死模型。每次开始新会话时，前端会把当前选择的模型传给后端。

当前白名单：

```text
gpt-realtime-2.1
gpt-realtime-2.1-mini
```

如果希望默认选择低成本版本，可以设置：

```dotenv
OPENAI_REALTIME_MODEL=gpt-realtime-2.1-mini
```

切换模型只对下一条新会话生效，已经建立的 Realtime 会话不会中途换模型。

## 4. Agent 提示词

本地 Docker 推荐把真实提示词文件挂载进容器：

```text
本机 prompts/company_agent.txt
    → 容器 /app/prompts/company_agent.txt
```

云端推荐配置：

```dotenv
AGENT_PROMPT_FILE=/var/data/company_agent.txt
AGENT_PROMPT_TEXT=完整提示词
```

当持久盘中还没有提示词文件时，服务会使用 `AGENT_PROMPT_TEXT` 创建文件。之后从前端保存提示词时，会更新持久盘中的文件，而不是修改 Docker 镜像。

## 5. 本机 Docker 运行

### 5.1 构建镜像

在项目根目录执行：

```bash
docker build -t voice-agent-demo:local .
```

### 5.2 前台启动

如果本机 `8787` 已被开发服务占用，可以把 Docker 映射到 `8790`：

```bash
docker run --name voice-agent-demo \
  -p 8790:10000 \
  --env-file .env \
  --env-file .env.auth \
  -e PORT=10000 \
  -e WEB_COOKIE_SECURE=false \
  -e CONVERSATION_DB_PATH=/var/data/conversations.sqlite3 \
  -e REALTIME_LOG_DIR=/var/data/logs \
  -v "$PWD/data:/var/data" \
  -v "$PWD/prompts/company_agent.txt:/app/prompts/company_agent.txt" \
  voice-agent-demo:local
```

打开：

```text
http://127.0.0.1:8790
```

本地 HTTP 环境应使用 `WEB_COOKIE_SECURE=false` 或 `auto`；公网 HTTPS 环境必须使用 `true`。

### 5.3 后台启动

```bash
docker run -d --name voice-agent-demo \
  --restart unless-stopped \
  -p 8790:10000 \
  --env-file .env \
  --env-file .env.auth \
  -e PORT=10000 \
  -e WEB_COOKIE_SECURE=false \
  -e CONVERSATION_DB_PATH=/var/data/conversations.sqlite3 \
  -e REALTIME_LOG_DIR=/var/data/logs \
  -v "$PWD/data:/var/data" \
  -v "$PWD/prompts/company_agent.txt:/app/prompts/company_agent.txt" \
  voice-agent-demo:local
```

常用管理命令：

```bash
docker ps
docker logs -f voice-agent-demo
docker stop voice-agent-demo
docker start voice-agent-demo
```

## 6. 云平台通用要求

云平台需要满足：

- 支持 Docker 容器；
- 支持长期运行的 HTTP 服务；
- 支持 WebSocket 升级和较长连接；
- 自动提供 HTTPS，浏览器端使用 `wss://`；
- 允许服务监听平台注入的 `PORT`；
- 最好提供持久磁盘或外部数据库；
- 允许安全配置 Secret 环境变量；
- 至少运行一个长期在线实例。

容器内部默认监听：

```text
0.0.0.0:${PORT:-10000}
```

健康检查：

```text
GET /healthz
```

正常返回：

```json
{"status":"ok"}
```

## 7. 持久化目录

推荐把云平台持久磁盘挂载到：

```text
/var/data
```

其中保存：

```text
/var/data/conversations.sqlite3
/var/data/company_agent.txt
/var/data/logs/
```

如果没有持久磁盘，容器重启或重新部署后，SQLite 会话记录、日志以及从前端修改的提示词可能丢失。

SQLite 模式只建议运行一个应用实例。需要多实例或正式生产环境时，应把会话存储迁移到 PostgreSQL 等外部数据库。

## 8. 登录保护

以下入口需要登录：

- 主测试页面；
- Agent 提示词配置接口；
- 历史会话接口；
- Realtime 语音 WebSocket。

`/healthz` 是唯一不需要登录的最小健康检查接口。

登录 Cookie 具有签名、有效期、HttpOnly 和 SameSite 属性。修改 `WEB_USERNAME`、`WEB_PASSWORD` 或 `WEB_SESSION_SECRET` 后，已有登录 Cookie 会失效。

## 9. 部署前检查

- [ ] `OPENAI_API_KEY` 只配置在平台 Secret 中；
- [ ] `WEB_PASSWORD` 至少 12 位且不是示例密码；
- [ ] `WEB_SESSION_SECRET` 是独立随机值；
- [ ] 公网设置 `WEB_COOKIE_SECURE=true`；
- [ ] 使用 HTTPS 和 WSS；
- [ ] `AGENT_PROMPT_TEXT` 使用真实提示词且未提交 Git；
- [ ] `/var/data` 已配置持久化；
- [ ] 只运行一个 SQLite 应用实例；
- [ ] `/healthz` 返回 200；
- [ ] 未登录访问主页会跳转 `/login`；
- [ ] 登录后可以选择模型并建立语音会话；
- [ ] 工具调用、转写、Token 和成本正常显示；
- [ ] 容器日志中没有输出 API Key。

## 10. 常见问题

### 页面能打开，但语音会话失败

检查 `OPENAI_API_KEY` 是否已注入运行中的容器，以及 OpenAI 账户是否有对应模型权限和余额。

### 登录后又跳回登录页

本地 HTTP 检查 `WEB_COOKIE_SECURE=false`；公网必须确认浏览器通过 HTTPS 访问，并使用 `WEB_COOKIE_SECURE=true`。

### 模型选择没有变化

模型在新会话建立时锁定。结束当前会话、创建空白会话、选择模型后再开始。

### 聊天记录重启后消失

检查 `CONVERSATION_DB_PATH` 是否位于持久磁盘，例如 `/var/data/conversations.sqlite3`。

### 前端修改提示词后重启丢失

检查 `AGENT_PROMPT_FILE` 是否位于持久磁盘，而不是 Docker 镜像的临时文件系统。
