---
id: va-moc-root
type: moc
status: evergreen
created: 2026-07-14
updated: 2026-07-14
tags: [voice-agent, moc]
aliases: [Voice Agent MOC]
---

# MOC - Voice Agent

这是整个语音 Agent 项目的总入口。

## 推荐阅读顺序

1. [[当前 PoC 架构]]：先理解系统边界和完整数据流。
2. [[OpenAI Realtime 的 Turn Detection]]：理解“用户什么时候说完”是谁判断的。
3. [[浏览器音频链路]]：把官方能力映射到前端和后端代码。
4. [[技术选型与云端架构]]：了解从 PoC 到云端产品的推荐演进路线。
5. [[云端部署 Runbook]]：开始部署时按清单执行。

## 主题索引

- OpenAI 与实时语音：[[MOC - OpenAI Realtime]]
- 工程、数据和部署：[[MOC - 工程架构]]
- 知识库维护：[[知识库规范]]

## 当前已接受的决策

- [[ADR-001 - 使用 OpenAI Realtime 端到端语音]]
- [[ADR-002 - 采用服务端 WebSocket 桥接]]
- [[ADR-003 - 本地 SQLite 云端 PostgreSQL]]
- [[ADR-004 - 云端使用 Docker 本地按需]]

## 模板

- [[通用笔记模板]]
- [[ADR 模板]]
- [[实验模板]]

## 实验记录

- [[实验记录说明]]
