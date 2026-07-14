---
id: va-adr-001-realtime-e2e
type: adr
status: accepted
created: 2026-07-14
updated: 2026-07-14
tags: [voice-agent, adr, openai, realtime]
aliases: []
---

# ADR-001 - 使用 OpenAI Realtime 端到端语音

上级：[[MOC - 工程架构]]

## 背景

公司现有 Agent 是 ASR → 文本 LLM → TTS 串联架构。本项目需要验证端到端多模态模型在自然度、响应速度、插话和工具调用方面的差异。

## 决策

PoC 使用 OpenAI Realtime speech-to-speech 模型作为核心链路。输入和输出转写只用于可观测性，不作为中间推理接口。

## 理由

- 直接验证目标技术，不在 PoC 中重建串联系统；
- 官方提供流式音频、Turn Detection、打断、工具和多轮会话；
- Python Agents SDK 能复用工具定义、审批和事件处理。

## 代价

- 对 OpenAI Realtime 模型和会话协议有依赖；
- 调试不能只看转写，需要同时看音频体验、原始事件和工具结果；
- 成本、延迟和模型行为需要用真实语音单独评测；
- 不能把端到端模型内部能力等同于可独立优化的 ASR/TTS 模块。

## 后续验证

- 与公司串联系统使用同一批语音话术和工具任务；
- 分开统计端到端体验、工具选择和参数正确率；
- 保留可切换模型、VAD 和工具 Schema 的测试台。

## 相关文档

- [[当前 PoC 架构]]
- [[OpenAI Realtime 的 Turn Detection]]
