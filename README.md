# OpenAI 端到端 Realtime 语音 Agent PoC

这是一个面向产品验证的 Python 原型：麦克风 PCM 音频直接发送给 Realtime 多模态模型，模型直接返回流式语音，同时可以调用本机模拟业务工具。输入转写只用于日志和观察，不参与 ASR → 文本 LLM → TTS 的串联推理。

当前默认模型是 `gpt-realtime-2.1`，对应 OpenAI 官方对低延迟 voice agent 的最新起点。Python Agents SDK 通过服务端 WebSocket 管理长连接、轮次、打断、工具循环和审批。

## 已包含的能力

- 本机麦克风输入与扬声器流式播放
- 本地浏览器测试台：连续多轮语音对话、实时文字记录和工具调用卡片
- 前端可配置模型、Voice、语速、推理强度、VAD、降噪、转写与工具策略
- SQLite 后端保存会话配置、转写和工具事件；不保存原始音频
- 实时显示并持久化每轮与整段通话的官方 Token 用量、价格快照和预估成本
- 自动汇总点餐时长、轮次、工具成功/失败、打断、下单完成与响应延迟，并支持人工评分
- Semantic VAD 自动判断说完，并支持 barge-in 打断
- 与公司截图一致的四个点餐工具：单菜加入、按 ID 更新、批量加入、最终下单
- 最终下单前的终端人工审批；可用 `--auto-approve` 做纯 Mock 测试
- `company` 与 `optimized` 两套工具定义，用于区分模型能力和工具 Schema 质量
- 文本单轮调试，以及可选图片输入
- 本地 JSONL 事件日志，不保存原始音频
- 不依赖 OpenAI API 的本地单元测试

## 1. 环境

本机已经创建：

```bash
conda activate openai-realtime-agent
```

如果以后需要重建：

```bash
conda env create -f environment.yml
```

## 2. 配置 API Key、登录账号与提示词

```bash
cp .env.example .env
```

在本机 `.env` 中填写 `OPENAI_API_KEY`。不要把真实 Key 提交到 Git，也不建议通过聊天发送。项目已在 `.gitignore` 中忽略 `.env`。

浏览器测试台采用后端登录保护。账号、密码和 Cookie 签名密钥也只放在 `.env`、本地 `.env.auth` 或云平台的 Secret/Environment Variables 中。当前本地项目使用 `.env.auth`，该文件已被 `.gitignore` 排除：

```dotenv
WEB_USERNAME=你的测试账号
WEB_PASSWORD=至少12位的强密码
WEB_SESSION_SECRET=使用下方命令生成的随机值
WEB_SESSION_TTL_SECONDS=43200
WEB_COOKIE_SECURE=auto
```

生成签名密钥：

```bash
openssl rand -hex 32
```

没有配置上述三项，服务会安全地拒绝访问，不会退回到无密码模式。登录成功后，后端签发带有效期和签名的 HttpOnly Cookie；修改账号、密码或签名密钥会让旧 Cookie 立即失效。连续登录失败五次会暂时限制该来源五分钟。

公司提示词到位后，可以直接替换 `prompts/company_agent.txt`，也可以在 `.env` 中修改 `AGENT_PROMPT_FILE` 指向另一个文件。

首次从 Git 克隆时，先创建本地提示词文件：

```bash
cp prompts/company_agent.example.txt prompts/company_agent.txt
```

`prompts/company_agent.txt` 可能包含公司的业务逻辑，已被 `.gitignore` 忽略；仓库只保存可公开的示例模板。

## 3. 推荐：使用浏览器测试台

启动本地服务：

```bash
voice-agent-web
```

然后打开 [http://127.0.0.1:8787](http://127.0.0.1:8787)，允许浏览器访问麦克风，在页面中选择输入设备并点击“开始语音对话”。浏览器版不读取 `INPUT_AUDIO_DEVICE` 和 `OUTPUT_AUDIO_DEVICE`：输入设备在页面中选择，输出使用 macOS 当前默认扬声器或耳机。

部署到公网时必须使用 HTTPS（浏览器麦克风和安全 WebSocket 都依赖安全上下文），并在云平台把 `WEB_COOKIE_SECURE` 设为 `true`。`/healthz` 是唯一无需登录的最小健康检查；主页、配置接口、聊天历史和语音 WebSocket 都要求有效登录 Cookie。当前是单账号内部测试保护，不等同于多用户权限系统；如果未来开放给客户，应升级为独立用户、密码哈希、权限控制、审计与托管身份服务。

页面可以在每次新会话开始前选择 `gpt-realtime-2.1` 或更快、低成本的 `gpt-realtime-2.1-mini`。注意正式模型名以 `-mini` 结尾，不是 `-min`。

展开“高级 Realtime 参数”可以配置 Voice、语速、推理强度、单轮输出上限、输出模式、工具策略、Semantic/Server VAD、打断、降噪、转写和并行工具调用。参数在新会话建立时生效，会话进行期间会锁定。

“转写提示词”只给输入音频转写模型提供菜名、品牌或专有词线索，不控制 Agent 的角色和工具行为。真正的公司 Agent 主提示词来自 `.env` 中 `AGENT_PROMPT_FILE` 指向的文件，当前默认是 `prompts/company_agent.txt`。页面中的“Agent 主提示词”可以读取、自由编辑并保存这个文件，不要求使用特定菜单格式。系统只把这份 Prompt 与工具定义提供给 Agent；Mock 工具不根据菜单判定业务正确性，只记录调用参数、更新演示状态并返回可观察结果，供测试者在时间线中人工判断。保存后的 Prompt 从下一次新会话开始生效，当前活动会话保持其启动时的 Prompt 快照。

一个浏览器会话会持续保留上下文和 Mock 购物车，因此可以连续追问或修改数量。页面会显示：

- 你和 Agent 的文字转写；转写仅用于观察，模型实际接收的仍是原始音频
- 每次工具调用的工具名、JSON 参数、执行状态和 Mock 返回结果
- 当前 Mock 购物车和最终下单结果
- `place_order` 的人工批准或拒绝按钮
- 每轮 Realtime 输入/输出 Token 与成本
- 整段通话总 Token、文字/音频/缓存/转写拆分和总成本
- 点餐过程指标与历史会话人工复核

后端会话记录写入 `data/conversations.sqlite3`，包括每次会话的参数快照、双方转写、工具参数、Mock 结果、官方 usage、价格快照、成本和人工评价，不包含原始音频。右侧“后端会话记录”可以查看或删除历史。

三个会话操作的语义不同：

- “结束本次会话”：断开当前 OpenAI Realtime Session，保留页面内容供检查并保存后端记录。
- “新建空白会话”：结束活动连接、清空前端时间线和购物车；下次开始会创建新的 Realtime Session 和新的 Mock 购物车，不会把上一条会话上下文发给模型。
- 历史记录中的“删除”：删除 SQLite 中的持久化记录，不影响其他会话。

建议佩戴耳机，避免 Agent 的声音被麦克风再次收录。

## 4. 命令行运行

先确认音频设备：

```bash
python -m voice_agent --list-devices
```

设备字段留空会使用 macOS 当前默认输入和输出。也可以把列表左侧编号写进 `.env`：

```dotenv
INPUT_AUDIO_DEVICE=0
OUTPUT_AUDIO_DEVICE=1
```

实时麦克风对话：

```bash
python -m voice_agent
```

建议佩戴耳机，避免扬声器声音被麦克风再次收录。macOS 第一次运行时需要允许终端访问麦克风。

用文本快速验证会话和工具调用：

```bash
python -m voice_agent --text "For pickup, add two popcorn chicken."
```

使用复刻公司截图的工具定义：

```bash
python -m voice_agent --tool-profile company
```

使用修正过描述和参数约束的工具定义：

```bash
python -m voice_agent --tool-profile optimized
```

附加图片验证视觉输入：

```bash
python -m voice_agent --text "请描述图片" --image /absolute/path/to/image.png
```

最终下单默认会在终端请求人工批准。只有在纯模拟测试中才使用：

```bash
python -m voice_agent --auto-approve
```

## 5. 本地验证

```bash
pytest
```

会话日志写入 `logs/session-*.jsonl`。日志包含转写和工具参数，可能有客户信息，应按敏感业务日志管理。

自动化工具调用准确率测试（先用文本隔离工具选择能力）：

```bash
voice-tool-eval --profile both
```

报告写入 `eval_results/tool-eval-*.json`，包含工具选择准确率、参数准确率和逐案例失败详情。之后再用相同案例录制语音输入，可以把语音识别理解造成的误差单独算出来。

完整 A/B 指标、测试话术和建议门槛见 `docs/experiment_plan.md`。

## 6. 部署到美国 Render

通用部署文件、环境变量和 Docker 运行说明见 [`docs/deployment_guide.md`](docs/deployment_guide.md)。

仓库根目录包含 `Dockerfile`、`.dockerignore` 和 `render.yaml`。Blueprint 默认部署到美国 Oregon，使用 Starter Web Service 和 1GB 持久磁盘，健康检查路径为 `/healthz`。

创建 Blueprint 时，Render 会要求填写以下 Secret，值不会写入 Git：

- `OPENAI_API_KEY`：OpenAI API Key
- `WEB_USERNAME`：公网测试账号
- `WEB_PASSWORD`：至少 12 位的强密码
- `AGENT_PROMPT_TEXT`：完整 Agent 主提示词；首次启动时写入持久磁盘

`WEB_SESSION_SECRET` 由 Render 自动生成。SQLite、日志和网页保存后的 Agent 提示词位于 `/var/data` 持久盘。公网环境强制使用安全 Cookie，Render 自动提供 HTTPS，前端会自动使用对应的 `wss://` WebSocket 地址。

该 Blueprint 会创建付费资源。按 2026-07-14 的 Render 官方价格，Starter Web Service 为 `$7/月`，1GB SSD 为 `$0.25/月`，不包含超额带宽和 OpenAI API 调用费。若临时改成 Free 实例，服务闲置 15 分钟会休眠，并且重启、休眠或部署后 SQLite 数据会丢失。

## 7. Obsidian 技术知识库

用 Obsidian 直接打开 `knowledge-base/` 目录即可。入口是 `knowledge-base/00-索引/MOC - Voice Agent.md`，里面包含：

- 当前 Turn Detection 的官方能力与本地工程实现边界
- 浏览器、Python 后端、OpenAI Realtime 和 Mock 工具的完整链路
- 前后端技术选型、WebSocket 架构、Docker 与云端部署建议
- 会话数据、隐私、安全和上线检查项
- ADR、实验和通用笔记模板

知识库使用 MOC（主题索引）建立正向链接，每篇子文档显式链接回上级 MOC；Obsidian 会据此自动生成反向链接。详细规则见 `knowledge-base/知识库规范.md`。

## 官方参考

- [Agents SDK 指南](https://developers.openai.com/api/docs/guides/agents)
- [Voice agents：Speech-to-Speech 与串联式架构选择](https://developers.openai.com/api/docs/guides/voice-agents)
- [Realtime 与音频概览](https://developers.openai.com/api/docs/guides/realtime)
- [Realtime 工具调用](https://developers.openai.com/api/docs/guides/realtime-mcp)
- [Realtime 会话事件与 function calling](https://developers.openai.com/api/docs/guides/realtime-conversations)
- [Realtime Voice Activity Detection](https://developers.openai.com/api/docs/guides/realtime-vad)
- [Python Agents SDK Realtime 指南](https://openai.github.io/openai-agents-python/realtime/guide/)
