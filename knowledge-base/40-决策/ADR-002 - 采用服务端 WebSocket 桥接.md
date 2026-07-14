---
id: va-adr-002-server-websocket-bridge
type: adr
status: accepted
created: 2026-07-14
updated: 2026-07-14
tags: [voice-agent, adr, websocket, architecture]
aliases: []
---

# ADR-002 - 采用服务端 WebSocket 桥接

上级：[[MOC - 工程架构]]

## 背景

浏览器可以通过 WebRTC 直连 OpenAI，也可以把音频发给自有后端，再由后端通过 WebSocket 连接 OpenAI。项目需要执行公司工具、保存会话事件，并避免在浏览器暴露长期 API Key。

## 决策

PoC 和云端 v1 使用浏览器 → Python 后端 → OpenAI 的双 WebSocket 桥接。只有在量化证明该中转成为关键延迟或成本瓶颈时，才评估浏览器 WebRTC 直连 + 服务端控制通道。

## 理由

- 工具、审批、业务状态和持久化集中在可信后端；
- API Key 不进入浏览器；
- 与 Python Agents SDK 和当前代码直接匹配；
- 前端协议只暴露产品需要的事件，便于观察和调试。

## 代价

- 后端承担双向音频带宽和长连接；
- 多一跳可能增加延迟；
- WebSocket 播放位置由客户端掌握，需要更精确的 playback tracker；
- 水平扩展必须考虑连接生命周期和优雅发布。

## 复核条件

- 中转增加的 P95 延迟超过产品预算；
- 服务端音频带宽成本成为主要成本；
- 精确打断/截断在 WebSocket 下无法满足体验；
- 已有成熟的 ephemeral token、sideband tools 和会话记录方案。

## 相关文档

- [[技术选型与云端架构]]
- [[浏览器音频链路]]
- [[OpenAI Realtime 的 Turn Detection]]
