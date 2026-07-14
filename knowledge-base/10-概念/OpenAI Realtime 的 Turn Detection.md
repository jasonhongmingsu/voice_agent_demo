---
id: va-concept-turn-detection
type: concept
status: evergreen
created: 2026-07-14
updated: 2026-07-14
tags: [voice-agent, openai, realtime, vad, turn-detection]
aliases: [Turn Detection, 回合检测, VAD]
---

# OpenAI Realtime 的 Turn Detection

上级：[[MOC - OpenAI Realtime]]

## 结论

当前项目没有在浏览器或 Python 后端实现一套自己的 VAD 算法。回合检测运行在 OpenAI Realtime 服务端，使用官方的 `session.audio.input.turn_detection` 能力；本地代码负责采集和转发音频、选择并校验参数、处理事件、停止被打断的播放。

因此它是“OpenAI 官方检测能力 + 本地工程集成”，不是纯工程自研，也不是零工程接入。

当前浏览器测试台的默认配置是：

```yaml
type: semantic_vad
eagerness: auto
create_response: true
interrupt_response: true
```

`auto` 按官方文档等价于 `medium`。输入音频为单声道 PCM16、24 kHz。

## 官方能力与本地工程的边界

| 环节 | 负责方 | 当前实现 |
|---|---|---|
| 判断用户开始说话 | OpenAI Realtime | VAD 产生 speech started 事件 |
| 判断用户说完 | OpenAI Realtime | Semantic VAD 或 Server VAD |
| 自动创建模型回复 | OpenAI Realtime | `create_response=true` |
| 用户插话时取消当前回复 | OpenAI Realtime + Agents SDK | `interrupt_response=true`，SDK处理事件和截断 |
| 麦克风采集 | 浏览器工程 | `getUserMedia` |
| 回声消除、浏览器降噪、自动增益 | 浏览器/系统能力 | Media constraints 开启 |
| 重采样和 PCM16 编码 | 浏览器工程 | 发送前转为 24 kHz PCM16 |
| 音频转发 | Python 工程 | 浏览器 WebSocket → `session.send_audio()` |
| 参数校验与配置映射 | Python 工程 | `RealtimeWebOptions.to_model_settings()` |
| 收到插话事件后停播 | 浏览器工程 | `audio_interrupted` → `clearPlayback()` |

## 两种官方 Turn Detection

### Semantic VAD

它根据用户话语是否在语义上已经完成来判断回合结束。拖尾、“嗯……”或未完成句式可以等待更久，完整陈述可以更快结束。

可调参数：

| 参数 | 作用 | 产品含义 |
|---|---|---|
| `eagerness=low` | 更愿意等待 | 减少抢话，响应更慢 |
| `eagerness=medium/auto` | 平衡 | 当前默认，适合作为基线 |
| `eagerness=high` | 尽快切分 | 响应更快，更可能误判停顿 |
| `create_response` | 回合结束后自动回复 | 对话场景通常开启 |
| `interrupt_response` | 用户说话时打断 Agent | 自然对话通常开启 |

适合：自然对话、句中停顿较多、希望减少 Agent 抢话的场景。

### Server VAD

它主要根据声音是否达到激活阈值以及静音持续时间切分音频。

| 参数 | 官方含义 | 调高后的趋势 |
|---|---|---|
| `threshold` | 语音激活阈值，0 到 1 | 更抗噪，但小声说话更可能漏检 |
| `prefix_padding_ms` | 检测到语音前保留的音频 | 更不易丢句首，但输入略长 |
| `silence_duration_ms` | 多少毫秒静音后认为说完 | 更少抢话，但响应更慢 |
| `idle_timeout_ms` | 空闲超时 | 可触发模型检查或提示用户 |
| `create_response` | 自动回复 | 开启后无需本地发 `response.create` |
| `interrupt_response` | 插话打断回复 | 开启后支持 barge-in |

适合：口令、短指令、环境相对稳定，或需要用确定的静音时长做实验的场景。

## 当前完整事件序列

```mermaid
sequenceDiagram
    participant U as 用户
    participant B as 浏览器
    participant P as Python 后端
    participant O as OpenAI Realtime

    U->>B: 对麦克风说话
    B->>B: 单声道采集、重采样、PCM16
    B->>P: WebSocket 二进制音频块
    P->>O: session.send_audio(audio)
    O-->>P: input_audio_buffer.speech_started
    O->>O: Semantic/Server VAD 判断结束
    O-->>P: input_audio_buffer.speech_stopped
    O->>O: create_response=true 自动推理
    O-->>P: 转写、工具、音频事件
    P-->>B: 文本事件与 PCM16 音频
    B-->>U: 时间线展示并播放语音
```

当用户在 Agent 说话时插话：OpenAI 检测 speech started，Agents SDK 发出 `audio_interrupted` 并处理取消/截断，本项目把该事件转给浏览器，浏览器立即清空尚未播放完的音频队列。

## 代码映射

- UI 收集参数：`web/app.js` 的 `collectSessionParams()`。
- 参数校验和官方字段映射：`src/voice_agent/realtime_options.py` 的 `from_query()`、`to_model_settings()`。
- SDK 会话配置：`src/voice_agent/agent.py` 的 `build_runner()`。
- 音频转发：`src/voice_agent/web_app.py` 的 `_receive_browser()`。
- 插话时停播：`web/app.js` 的 `handleSocketMessage()` 和 `clearPlayback()`。
- 默认设置回归测试：`tests/test_realtime_options.py`。

## 当前打断实现的精度限制

官方文档区分 WebRTC/SIP 和 WebSocket：WebRTC/SIP 的服务端知道实际播放位置；WebSocket 的音频由客户端播放，因此客户端需要停止播放并报告/处理精确截断位置。

当前链路确实能在插话时停止浏览器播放。Agents SDK 在没有自定义 `RealtimePlaybackTracker` 时，会假定收到的音频立即按实时速度播放；但浏览器为了平滑播放会排队音频块。这意味着网络抖动或播放队列变长时，SDK估算的“用户已经听到哪里”可能和真实位置有偏差。

上线前建议：

1. 为浏览器播放的音频块增加 `item_id/content_index` 关联。
2. 浏览器周期性或按块上报实际已播放毫秒数。
3. 后端接入 Agents SDK 的自定义 `RealtimePlaybackTracker`。
4. 记录插话发生时的队列长度、估算位置和实际停播时刻。
5. 用“Agent 说长句时在不同位置插话”的固定测试集验证上下文截断。

## 调参方法

不要凭主观一次调完。固定耳机、麦克风距离和网络，至少记录：

- 首字到 `speech_started` 的延迟；
- 用户说完到第一段 Agent 音频的延迟；
- 句中停顿被误判为结束的比例；
- Agent 抢话率；
- 小声说话漏检率；
- 插话后 Agent 停声延迟；
- 截断后追问“你刚才说到哪里”的一致性。

点餐长句建议先以 `semantic_vad + auto` 为基线；若主要问题是抢话，尝试 `low`；若主要问题是响应慢，尝试 `high`。只有需要精确研究静音和响度边界时，再切到 Server VAD 分别扫描 `threshold` 与 `silence_duration_ms`。

## 官方来源

- [OpenAI Realtime VAD](https://developers.openai.com/api/docs/guides/realtime-vad)，访问于 2026-07-14。
- [OpenAI Realtime conversations：Interruption and Truncation](https://developers.openai.com/api/docs/guides/realtime-conversations)，访问于 2026-07-14。
- [OpenAI Agents SDK Realtime guide](https://openai.github.io/openai-agents-python/realtime/guide/)，访问于 2026-07-14。
- [OpenAI Agents SDK Realtime config](https://openai.github.io/openai-agents-python/ref/realtime/config/)，访问于 2026-07-14。

## 相关文档

- [[浏览器音频链路]]
- [[当前 PoC 架构]]
- [[ADR-002 - 采用服务端 WebSocket 桥接]]
