---
id: va-architecture-current-poc
type: architecture
status: evergreen
created: 2026-07-14
updated: 2026-07-14
tags: [voice-agent, architecture, realtime, poc]
aliases: [当前 Voice Agent 架构]
---

# 当前 PoC 架构

上级：[[MOC - 工程架构]]

## 一句话架构

浏览器负责采集和播放，Python 后端持有 OpenAI API Key、Realtime 会话、工具和数据库，OpenAI Realtime 模型端到端接收音频并返回音频。

```mermaid
flowchart LR
    U["测试者"] -->|语音| F["浏览器测试台<br/>HTML/CSS/JavaScript"]
    F -->|"PCM16 24 kHz<br/>WebSocket"| B["Python Starlette 后端"]
    B -->|"Agents SDK<br/>Realtime WebSocket"| O["OpenAI Realtime"]
    O -->|"音频、转写、工具事件"| B
    B -->|"PCM16 + JSON 事件"| F
    B --> T["Mock 点餐工具"]
    B --> D[("SQLite 会话记录")]
    F -->|语音播放与时间线| U
```

## 组件职责

| 组件 | 当前技术 | 职责 |
|---|---|---|
| 浏览器测试台 | 原生 HTML/CSS/JS + Web Audio API | 麦克风、播放、参数面板、转写和工具卡片 |
| Web 后端 | Starlette + Uvicorn | 静态页面、WebSocket、中转音频和会话事件、历史接口 |
| Agent 编排 | OpenAI Agents SDK for Python | Realtime 会话、工具循环、工具审批、事件抽象 |
| 模型 | OpenAI Realtime | 端到端音频理解/生成、Turn Detection、工具选择 |
| Mock 业务 | Python 内存对象 | 购物车和下单结果 |
| 持久化 | SQLite | 会话配置、转写、工具参数和结果；不存原始音频 |

## 为什么仍然是端到端语音

转写文本用于观察和历史记录，不作为推理链路的输入。核心路径是：

`用户音频 → Realtime 多模态模型 → 模型音频`

而不是：

`用户音频 → 独立 ASR → 文本 LLM → 独立 TTS`

因此转写出现小误差，不代表模型实际只看到了这段错误文本。

## 会话边界

- 每次点击“开始语音对话”会建立一个新的浏览器 WebSocket 和 OpenAI Realtime Session。
- 同一活动会话内保留多轮上下文和同一个 Mock 购物车。
- “结束本次会话”断开连接，但保留页面内容和数据库记录。
- “新建空白会话”清空前端，并保证下一次建立全新的模型会话和购物车。
- 历史记录的删除只影响 SQLite，不会改变其他模型会话。

详见 [[会话状态、数据与隐私]]。

## 工具链路

1. 工具 Schema 和描述随会话配置发送给模型。
2. 模型根据语音上下文生成工具名和 JSON 参数。
3. Agents SDK 执行本地 Python Mock 工具。
4. 工具开始、审批、结束和结果事件被写入 SQLite，并实时显示在前端。
5. 工具输出回到模型，使模型可以继续语音回复。

## 当前适用范围

适合：单机内部测试、产品体验验证、工具调用 Schema 比较、短期小规模演示。

尚不适合作为正式云端系统的部分：身份认证、多租户隔离、PostgreSQL、限流、可观测性、精确播放位置跟踪、部署健康检查、云端密钥管理和数据保留策略。

## 相关文档

- [[OpenAI Realtime 的 Turn Detection]]
- [[浏览器音频链路]]
- [[技术选型与云端架构]]
- [[ADR-001 - 使用 OpenAI Realtime 端到端语音]]
