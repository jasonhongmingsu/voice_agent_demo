const SAMPLE_RATE = 24000;

const elements = {
  sessionPill: document.querySelector("#sessionPill"),
  sessionStatus: document.querySelector("#sessionStatus"),
  voiceState: document.querySelector("#voiceState"),
  voiceStateText: document.querySelector("#voiceStateText"),
  startButton: document.querySelector("#startButton"),
  stopButton: document.querySelector("#stopButton"),
  newSessionButton: document.querySelector("#newSessionButton"),
  modelSelect: document.querySelector("#modelSelect"),
  profileSelect: document.querySelector("#profileSelect"),
  toolCatalogButton: document.querySelector("#toolCatalogButton"),
  toolCatalogCount: document.querySelector("#toolCatalogCount"),
  toolCatalogDialog: document.querySelector("#toolCatalogDialog"),
  closeToolCatalogButton: document.querySelector("#closeToolCatalogButton"),
  toolCatalogProfile: document.querySelector("#toolCatalogProfile"),
  toolCatalogStatus: document.querySelector("#toolCatalogStatus"),
  toolCatalogList: document.querySelector("#toolCatalogList"),
  toolSpecTemplate: document.querySelector("#toolSpecTemplate"),
  micSelect: document.querySelector("#micSelect"),
  voiceSelect: document.querySelector("#voiceSelect"),
  speedInput: document.querySelector("#speedInput"),
  reasoningSelect: document.querySelector("#reasoningSelect"),
  maxTokensSelect: document.querySelector("#maxTokensSelect"),
  outputModalitySelect: document.querySelector("#outputModalitySelect"),
  toolChoiceSelect: document.querySelector("#toolChoiceSelect"),
  vadTypeSelect: document.querySelector("#vadTypeSelect"),
  semanticVadFields: document.querySelector("#semanticVadFields"),
  serverVadFields: document.querySelector("#serverVadFields"),
  eagernessSelect: document.querySelector("#eagernessSelect"),
  thresholdInput: document.querySelector("#thresholdInput"),
  prefixPaddingInput: document.querySelector("#prefixPaddingInput"),
  silenceDurationInput: document.querySelector("#silenceDurationInput"),
  idleTimeoutSelect: document.querySelector("#idleTimeoutSelect"),
  interruptResponseInput: document.querySelector("#interruptResponseInput"),
  createResponseInput: document.querySelector("#createResponseInput"),
  noiseReductionSelect: document.querySelector("#noiseReductionSelect"),
  transcriptionModelSelect: document.querySelector("#transcriptionModelSelect"),
  transcriptionLanguageInput: document.querySelector("#transcriptionLanguageInput"),
  transcriptionPromptInput: document.querySelector("#transcriptionPromptInput"),
  parallelToolCallsInput: document.querySelector("#parallelToolCallsInput"),
  agentPromptInput: document.querySelector("#agentPromptInput"),
  agentPromptPath: document.querySelector("#agentPromptPath"),
  agentPromptCharacters: document.querySelector("#agentPromptCharacters"),
  saveAgentPromptButton: document.querySelector("#saveAgentPromptButton"),
  agentPromptStatus: document.querySelector("#agentPromptStatus"),
  modelName: document.querySelector("#modelName"),
  voiceName: document.querySelector("#voiceName"),
  sessionIdLabel: document.querySelector("#sessionIdLabel"),
  timeline: document.querySelector("#timeline"),
  emptyState: document.querySelector("#emptyState"),
  textForm: document.querySelector("#textForm"),
  textInput: document.querySelector("#textInput"),
  sendButton: document.querySelector("#sendButton"),
  messageTemplate: document.querySelector("#messageTemplate"),
  toolTemplate: document.querySelector("#toolTemplate"),
  usageTemplate: document.querySelector("#usageTemplate"),
  cartList: document.querySelector("#cartList"),
  cartCount: document.querySelector("#cartCount"),
  usageSource: document.querySelector("#usageSource"),
  usageTotalCost: document.querySelector("#usageTotalCost"),
  usageTotalTokens: document.querySelector("#usageTotalTokens"),
  usageInputTokens: document.querySelector("#usageInputTokens"),
  usageOutputTokens: document.querySelector("#usageOutputTokens"),
  usageCachedTokens: document.querySelector("#usageCachedTokens"),
  usageRealtimeTokens: document.querySelector("#usageRealtimeTokens"),
  usageTranscriptionTokens: document.querySelector("#usageTranscriptionTokens"),
  usageInputAudioTokens: document.querySelector("#usageInputAudioTokens"),
  usageOutputAudioTokens: document.querySelector("#usageOutputAudioTokens"),
  usageInputCost: document.querySelector("#usageInputCost"),
  usageOutputCost: document.querySelector("#usageOutputCost"),
  usageTranscriptionCost: document.querySelector("#usageTranscriptionCost"),
  usagePriceDate: document.querySelector("#usagePriceDate"),
  metricOrderState: document.querySelector("#metricOrderState"),
  metricDuration: document.querySelector("#metricDuration"),
  metricUserTurns: document.querySelector("#metricUserTurns"),
  metricToolCalls: document.querySelector("#metricToolCalls"),
  metricToolFailures: document.querySelector("#metricToolFailures"),
  metricInterruptions: document.querySelector("#metricInterruptions"),
  metricLatency: document.querySelector("#metricLatency"),
  evaluationSection: document.querySelector("#evaluationSection"),
  evaluationCorrectness: document.querySelector("#evaluationCorrectness"),
  evaluationRating: document.querySelector("#evaluationRating"),
  evaluationNotes: document.querySelector("#evaluationNotes"),
  saveEvaluationButton: document.querySelector("#saveEvaluationButton"),
  evaluationStatus: document.querySelector("#evaluationStatus"),
  sessionHistoryList: document.querySelector("#sessionHistoryList"),
  refreshHistoryButton: document.querySelector("#refreshHistoryButton"),
  clearHistoryButton: document.querySelector("#clearHistoryButton"),
};

const EMPTY_TIMELINE_HTML = elements.timeline.innerHTML;
const sessionControls = [...document.querySelectorAll("[data-session-control]")];

const state = {
  socket: null,
  stream: null,
  audioContext: null,
  inputSource: null,
  processor: null,
  muteGain: null,
  nextPlayTime: 0,
  playbackSources: new Set(),
  messageNodes: new Map(),
  toolNodes: new Map(),
  usageNodes: new Map(),
  started: false,
  sessionId: null,
  sessionEnded: false,
  viewingSessionId: null,
  promptSha256: null,
  toolCatalogProfile: null,
};

function setConnectionStatus(label, mode = "idle") {
  elements.sessionStatus.textContent = label;
  elements.sessionPill.classList.toggle("connected", mode === "connected");
  elements.sessionPill.classList.toggle("error", mode === "error");
}

function setVoiceState(label, active = false) {
  elements.voiceStateText.textContent = label;
  elements.voiceState.classList.toggle("active", active);
}

function setControls(active) {
  elements.startButton.disabled = active;
  elements.stopButton.disabled = !active;
  sessionControls.forEach((control) => { control.disabled = active; });
  elements.textInput.disabled = !active;
  elements.sendButton.disabled = !active;
}

function scrollTimeline() {
  requestAnimationFrame(() => {
    elements.timeline.scrollTop = elements.timeline.scrollHeight;
  });
}

function removeEmptyState() {
  if (elements.emptyState?.isConnected) elements.emptyState.remove();
}

function resetCart() {
  elements.cartList.innerHTML = '<div class="cart-empty">等待工具写入购物车</div>';
  elements.cartCount.textContent = "0";
}

function resetDisplay() {
  clearPlayback();
  state.messageNodes.clear();
  state.toolNodes.clear();
  state.usageNodes.clear();
  elements.timeline.innerHTML = EMPTY_TIMELINE_HTML;
  elements.emptyState = elements.timeline.querySelector("#emptyState");
  resetCart();
  renderUsageSummary(null);
  renderSessionMetrics(null);
  elements.evaluationSection.hidden = true;
  elements.evaluationStatus.textContent = "";
  state.viewingSessionId = null;
}

function formatInteger(value) {
  return new Intl.NumberFormat("zh-CN").format(Number(value || 0));
}

function formatUsd(value) {
  const amount = Number(value || 0);
  return `$${amount.toFixed(amount >= 1 ? 4 : 6)}`;
}

function formatDuration(seconds) {
  const total = Math.max(0, Math.round(Number(seconds || 0)));
  if (total < 60) return `${total} 秒`;
  const minutes = Math.floor(total / 60);
  const remainder = total % 60;
  return `${minutes} 分 ${remainder} 秒`;
}

function renderUsageSummary(summary) {
  const usage = summary || {};
  const costs = usage.cost_usd || {};
  const inputDetails = usage.realtime_input_details || {};
  const outputDetails = usage.realtime_output_details || {};
  elements.usageTotalCost.textContent = formatUsd(costs.total);
  elements.usageTotalTokens.textContent = formatInteger(usage.total_tokens);
  elements.usageInputTokens.textContent = formatInteger(usage.input_tokens);
  elements.usageOutputTokens.textContent = formatInteger(usage.output_tokens);
  elements.usageCachedTokens.textContent = formatInteger(usage.cached_tokens);
  elements.usageRealtimeTokens.textContent = formatInteger(usage.realtime_total_tokens);
  elements.usageTranscriptionTokens.textContent = formatInteger(usage.transcription_total_tokens);
  elements.usageInputAudioTokens.textContent = formatInteger(inputDetails.audio);
  elements.usageOutputAudioTokens.textContent = formatInteger(outputDetails.audio);
  elements.usageInputCost.textContent = formatUsd(costs.realtime_input);
  elements.usageOutputCost.textContent = formatUsd(costs.realtime_output);
  elements.usageTranscriptionCost.textContent = formatUsd(costs.transcription);
  const priceDates = usage.price_snapshot_dates || [];
  elements.usagePriceDate.textContent = `价格快照：${priceDates.join("、") || "—"}；缓存 Token 已包含在输入 Token 中。`;
  elements.usageSource.classList.toggle("reported", Boolean(usage.has_usage));
  if (!usage.has_usage) elements.usageSource.textContent = "等待数据";
  else if (costs.is_estimate) elements.usageSource.textContent = "Token 精确 · 成本估算";
  else elements.usageSource.textContent = "OpenAI 官方 usage";
}

function renderSessionMetrics(metrics) {
  const values = metrics || {};
  elements.metricDuration.textContent = formatDuration(values.duration_seconds);
  elements.metricUserTurns.textContent = formatInteger(values.user_turn_count);
  elements.metricToolCalls.textContent = formatInteger(values.tool_call_count);
  elements.metricToolFailures.textContent = formatInteger(values.tool_failure_count);
  elements.metricInterruptions.textContent = formatInteger(values.interruption_count);
  elements.metricLatency.textContent = values.average_response_latency_ms == null
    ? "—"
    : `${formatInteger(Math.round(values.average_response_latency_ms))} ms`;
  elements.metricOrderState.textContent = values.order_completed ? "已完成下单" : "未下单";
  elements.metricOrderState.classList.toggle("complete", Boolean(values.order_completed));
}

function updatePromptCharacterCount() {
  elements.agentPromptCharacters.textContent = `${formatInteger(elements.agentPromptInput.value.length)} 字符`;
}

function handleAgentPromptInput() {
  updatePromptCharacterCount();
  setPromptStatus("当前修改尚未保存");
}

function setPromptStatus(message, error = false) {
  elements.agentPromptStatus.textContent = message;
  elements.agentPromptStatus.classList.toggle("error", error);
}

async function loadAgentPrompt() {
  try {
    const response = await fetch("/api/prompt");
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "提示词加载失败");
    elements.agentPromptInput.value = payload.prompt || "";
    elements.agentPromptPath.textContent = `提示词文件：${payload.path || "—"}`;
    state.promptSha256 = payload.sha256 || null;
    updatePromptCharacterCount();
    setPromptStatus("已加载当前公司 Agent 提示词");
  } catch (error) {
    setPromptStatus(error.message || "提示词加载失败", true);
  }
}

async function saveAgentPrompt() {
  const prompt = elements.agentPromptInput.value.trim();
  if (!prompt) {
    setPromptStatus("提示词不能为空", true);
    return;
  }
  elements.saveAgentPromptButton.disabled = true;
  setPromptStatus("正在保存…");
  try {
    const response = await fetch("/api/prompt", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "保存失败");
    state.promptSha256 = payload.sha256 || null;
    elements.agentPromptInput.value = payload.prompt;
    elements.agentPromptPath.textContent = `提示词文件：${payload.path}`;
    updatePromptCharacterCount();
    setPromptStatus(
      state.socket?.readyState === WebSocket.OPEN
        ? "保存成功；当前会话保持原 Prompt，下一次新会话生效"
        : "保存成功；下一次新会话将使用新 Prompt",
    );
  } catch (error) {
    setPromptStatus(error.message || "保存失败", true);
  } finally {
    elements.saveAgentPromptButton.disabled = false;
  }
}

function setToolCatalogStatus(message, error = false) {
  elements.toolCatalogStatus.textContent = message;
  elements.toolCatalogStatus.classList.toggle("error", error);
}

function renderToolCatalog(payload) {
  elements.toolCatalogList.replaceChildren();
  elements.toolCatalogProfile.textContent = payload.profile;
  elements.toolCatalogCount.textContent = String(payload.count);
  state.toolCatalogProfile = payload.profile;

  payload.tools.forEach((tool) => {
    const node = elements.toolSpecTemplate.content.firstElementChild.cloneNode(true);
    node.querySelector(".tool-spec-name").textContent = tool.name;
    node.querySelector(".tool-spec-description").textContent = tool.description;
    node.querySelector(".tool-strict-badge").textContent = tool.strict
      ? "Strict Schema"
      : "非 Strict Schema";
    const approvalBadge = node.querySelector(".tool-approval-badge");
    approvalBadge.hidden = !tool.needs_approval;

    const tableBody = node.querySelector(".tool-parameter-table tbody");
    tool.parameters.forEach((parameter) => {
      const row = document.createElement("tr");
      const nameCell = document.createElement("td");
      const typeCell = document.createElement("td");
      const requirementCell = document.createElement("td");
      const descriptionCell = document.createElement("td");
      const requirement = document.createElement("span");

      nameCell.textContent = parameter.name;
      typeCell.textContent = parameter.type;
      requirement.className = "parameter-requirement";
      if (parameter.required) {
        requirement.textContent = parameter.nullable ? "必传 · 可为 null" : "必传";
      } else {
        requirement.textContent = "可选";
        requirement.classList.add("optional");
      }
      requirementCell.append(requirement);

      const constraints = [];
      if (parameter.minimum != null) constraints.push(`最小值 ${parameter.minimum}`);
      if (parameter.maximum != null) constraints.push(`最大值 ${parameter.maximum}`);
      descriptionCell.textContent = [
        parameter.description,
        constraints.length ? `（${constraints.join("，")}）` : "",
      ].filter(Boolean).join(" ");

      row.append(nameCell, typeCell, requirementCell, descriptionCell);
      tableBody.append(row);
    });

    node.querySelector(".tool-input-schema").textContent = JSON.stringify(
      tool.input_schema,
      null,
      2,
    );
    node.querySelector(".tool-output-success").textContent = JSON.stringify(
      tool.output_examples.success,
      null,
      2,
    );
    node.querySelector(".tool-output-failure").textContent = JSON.stringify(
      tool.output_examples.failure,
      null,
      2,
    );
    elements.toolCatalogList.append(node);
  });
  setToolCatalogStatus(`已加载 ${payload.count} 个工具；内容对应 ${payload.profile} 配置。`);
}

async function loadToolCatalog() {
  const profile = elements.profileSelect.value;
  setToolCatalogStatus("正在加载工具定义…");
  elements.toolCatalogList.replaceChildren();
  try {
    const response = await fetch(`/api/tools?profile=${encodeURIComponent(profile)}`);
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "工具定义加载失败");
    renderToolCatalog(payload);
  } catch (error) {
    setToolCatalogStatus(error.message || "工具定义加载失败", true);
  }
}

function toggleVadFields() {
  const semantic = elements.vadTypeSelect.value === "semantic_vad";
  elements.semanticVadFields.hidden = !semantic;
  elements.serverVadFields.hidden = semantic;
}

function collectSessionParams() {
  return new URLSearchParams({
    model: elements.modelSelect.value,
    profile: elements.profileSelect.value,
    voice: elements.voiceSelect.value,
    speed: elements.speedInput.value,
    reasoning_effort: elements.reasoningSelect.value,
    max_output_tokens: elements.maxTokensSelect.value,
    output_modality: elements.outputModalitySelect.value,
    tool_choice: elements.toolChoiceSelect.value,
    vad_type: elements.vadTypeSelect.value,
    eagerness: elements.eagernessSelect.value,
    threshold: elements.thresholdInput.value,
    prefix_padding_ms: elements.prefixPaddingInput.value,
    silence_duration_ms: elements.silenceDurationInput.value,
    idle_timeout_ms: elements.idleTimeoutSelect.value,
    interrupt_response: String(elements.interruptResponseInput.checked),
    create_response: String(elements.createResponseInput.checked),
    noise_reduction: elements.noiseReductionSelect.value,
    transcription_model: elements.transcriptionModelSelect.value,
    transcription_language: elements.transcriptionLanguageInput.value.trim() || "auto",
    transcription_prompt: elements.transcriptionPromptInput.value.trim(),
    parallel_tool_calls: String(elements.parallelToolCallsInput.checked),
  });
}

function applyDefaultConfig(config) {
  if (!config) return;
  const assignments = [
    [elements.modelSelect, config.model],
    [elements.profileSelect, config.tool_profile],
    [elements.voiceSelect, config.voice],
    [elements.reasoningSelect, config.reasoning_effort || "default"],
    [elements.maxTokensSelect, String(config.max_output_tokens ?? "inf")],
    [elements.outputModalitySelect, config.output_modality],
    [elements.toolChoiceSelect, config.tool_choice],
    [elements.vadTypeSelect, config.vad_type],
    [elements.eagernessSelect, config.eagerness],
    [elements.idleTimeoutSelect, config.idle_timeout_ms == null ? "off" : String(config.idle_timeout_ms)],
    [elements.noiseReductionSelect, config.noise_reduction || "off"],
    [elements.transcriptionModelSelect, config.transcription_model || "off"],
  ];
  assignments.forEach(([element, value]) => {
    if (value != null && [...element.options].some((option) => option.value === value)) {
      element.value = value;
    }
  });
  elements.speedInput.value = String(config.speed ?? 1);
  elements.thresholdInput.value = String(config.threshold ?? 0.5);
  elements.prefixPaddingInput.value = String(config.prefix_padding_ms ?? 300);
  elements.silenceDurationInput.value = String(config.silence_duration_ms ?? 500);
  elements.interruptResponseInput.checked = config.interrupt_response !== false;
  elements.createResponseInput.checked = config.create_response !== false;
  elements.parallelToolCallsInput.checked = config.parallel_tool_calls !== false;
  elements.transcriptionLanguageInput.value = config.transcription_language || "auto";
  elements.transcriptionPromptInput.value = config.transcription_prompt || "";
  elements.modelName.textContent = elements.modelSelect.value;
  elements.voiceName.textContent = `Voice · ${elements.voiceSelect.value}`;
  toggleVadFields();
}

async function loadDevices() {
  if (!navigator.mediaDevices?.enumerateDevices) return;
  const devices = await navigator.mediaDevices.enumerateDevices();
  const previous = elements.micSelect.value;
  elements.micSelect.innerHTML = '<option value="">系统默认麦克风</option>';
  devices.filter((device) => device.kind === "audioinput").forEach((device, index) => {
    const option = document.createElement("option");
    option.value = device.deviceId;
    option.textContent = device.label || `麦克风 ${index + 1}`;
    elements.micSelect.append(option);
  });
  if ([...elements.micSelect.options].some((option) => option.value === previous)) {
    elements.micSelect.value = previous;
  }
}

function downsampleToPCM16(input, inputRate) {
  if (inputRate === SAMPLE_RATE) {
    const output = new Int16Array(input.length);
    for (let index = 0; index < input.length; index += 1) {
      const sample = Math.max(-1, Math.min(1, input[index]));
      output[index] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
    }
    return output;
  }
  const ratio = inputRate / SAMPLE_RATE;
  const length = Math.round(input.length / ratio);
  const output = new Int16Array(length);
  let inputOffset = 0;
  for (let outputOffset = 0; outputOffset < length; outputOffset += 1) {
    const nextOffset = Math.round((outputOffset + 1) * ratio);
    let total = 0;
    let count = 0;
    for (let index = inputOffset; index < nextOffset && index < input.length; index += 1) {
      total += input[index];
      count += 1;
    }
    const sample = Math.max(-1, Math.min(1, total / Math.max(1, count)));
    output[outputOffset] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
    inputOffset = nextOffset;
  }
  return output;
}

function startMicrophoneCapture() {
  const context = state.audioContext;
  state.inputSource = context.createMediaStreamSource(state.stream);
  state.processor = context.createScriptProcessor(2048, 1, 1);
  state.muteGain = context.createGain();
  state.muteGain.gain.value = 0;
  state.processor.onaudioprocess = (event) => {
    if (!state.socket || state.socket.readyState !== WebSocket.OPEN) return;
    const channel = event.inputBuffer.getChannelData(0);
    const pcm = downsampleToPCM16(channel, context.sampleRate);
    state.socket.send(pcm.buffer);
  };
  state.inputSource.connect(state.processor);
  state.processor.connect(state.muteGain);
  state.muteGain.connect(context.destination);
  setVoiceState("正在聆听", true);
}

function playPCM16(arrayBuffer) {
  const pcm = new Int16Array(arrayBuffer);
  if (!pcm.length || !state.audioContext) return;
  const floatData = new Float32Array(pcm.length);
  for (let index = 0; index < pcm.length; index += 1) {
    floatData[index] = pcm[index] / 0x8000;
  }
  const buffer = state.audioContext.createBuffer(1, floatData.length, SAMPLE_RATE);
  buffer.copyToChannel(floatData, 0);
  const source = state.audioContext.createBufferSource();
  source.buffer = buffer;
  source.connect(state.audioContext.destination);
  const now = state.audioContext.currentTime;
  const startAt = Math.max(now + 0.015, state.nextPlayTime);
  source.start(startAt);
  state.nextPlayTime = startAt + buffer.duration;
  state.playbackSources.add(source);
  source.onended = () => state.playbackSources.delete(source);
  setVoiceState("Agent 正在说话", true);
}

function clearPlayback() {
  state.playbackSources.forEach((source) => {
    try { source.stop(); } catch (_) { /* already stopped */ }
  });
  state.playbackSources.clear();
  if (state.audioContext) state.nextPlayTime = state.audioContext.currentTime;
}

function upsertTranscript(payload) {
  removeEmptyState();
  let node = state.messageNodes.get(payload.item_id);
  if (!node) {
    node = elements.messageTemplate.content.firstElementChild.cloneNode(true);
    node.classList.add(payload.role);
    node.querySelector(".message-meta").textContent = payload.role === "user" ? "YOU" : "AGENT";
    elements.timeline.append(node);
    state.messageNodes.set(payload.item_id, node);
  }
  node.querySelector(".message-bubble").textContent = payload.text;
  scrollTimeline();
}

function getToolNode(payload) {
  removeEmptyState();
  let node = state.toolNodes.get(payload.event_id);
  if (!node) {
    node = elements.toolTemplate.content.firstElementChild.cloneNode(true);
    node.querySelector(".tool-name").textContent = payload.tool;
    elements.timeline.append(node);
    state.toolNodes.set(payload.event_id, node);
  }
  node.querySelector(".tool-arguments").textContent = JSON.stringify(payload.arguments, null, 2);
  return node;
}

function handleToolApproval(payload, readOnly = false) {
  const node = getToolNode(payload);
  const status = node.querySelector(".tool-status");
  const actions = node.querySelector(".approval-actions");
  status.textContent = readOnly ? "曾等待批准" : "等待批准";
  actions.hidden = readOnly;
  if (readOnly) return;
  const resolve = (approved) => {
    if (!state.socket || state.socket.readyState !== WebSocket.OPEN) return;
    state.socket.send(JSON.stringify({
      type: approved ? "approve_tool" : "reject_tool",
      call_id: payload.call_id,
    }));
    actions.hidden = true;
    status.textContent = approved ? "已批准，执行中" : "已拒绝";
    if (!approved) node.classList.add("rejected");
  };
  node.querySelector(".approve-button").onclick = () => resolve(true);
  node.querySelector(".reject-button").onclick = () => resolve(false);
  scrollTimeline();
}

function handleToolStart(payload, readOnly = false) {
  const node = getToolNode(payload);
  node.querySelector(".tool-status").textContent = readOnly ? "已调用" : "执行中";
  if (!readOnly) setVoiceState("正在调用工具", true);
  scrollTimeline();
}

function handleToolEnd(payload, readOnly = false) {
  const node = getToolNode(payload);
  const succeeded = payload.output?.ok !== false;
  node.classList.add(succeeded ? "success" : "rejected");
  node.querySelector(".tool-status").textContent = succeeded ? "调用成功" : "调用失败";
  const resultSection = node.querySelector(".tool-result-section");
  resultSection.hidden = false;
  node.querySelector(".tool-result").textContent = JSON.stringify(payload.output, null, 2);
  node.querySelector(".approval-actions").hidden = true;
  updateCartFromTool(payload.output);
  if (!readOnly) setVoiceState("正在聆听", true);
  scrollTimeline();
}

function handleUsage(payload) {
  if (payload.usage_summary) renderUsageSummary(payload.usage_summary);
  if (payload.metrics) renderSessionMetrics(payload.metrics);
  const usage = payload.usage;
  if (!usage || usage.kind !== "realtime_response") return;
  removeEmptyState();
  const nodeId = String(usage.response_id || `usage-${state.usageNodes.size + 1}`);
  let node = state.usageNodes.get(nodeId);
  if (!node) {
    node = elements.usageTemplate.content.firstElementChild.cloneNode(true);
    elements.timeline.append(node);
    state.usageNodes.set(nodeId, node);
  }
  const tokens = usage.tokens || {};
  node.querySelector(".turn-usage-tokens").textContent = `${formatInteger(tokens.total)} Token`;
  node.querySelector(".turn-usage-split").textContent = `${formatInteger(tokens.input)} / ${formatInteger(tokens.output)}`;
  node.querySelector(".turn-usage-cost").textContent = formatUsd(usage.cost?.total_usd);
  scrollTimeline();
}

function updateCartFromTool(output) {
  if (!output || typeof output !== "object") return;
  let cart = output.cart;
  if (output.order?.status === "placed") cart = [];
  if (!Array.isArray(cart)) return;
  elements.cartList.innerHTML = "";
  if (!cart.length) {
    const empty = document.createElement("div");
    empty.className = "cart-empty";
    empty.textContent = output.order ? `订单 ${output.order.orderId} 已提交` : "购物车为空";
    elements.cartList.append(empty);
  } else {
    cart.forEach((item) => {
      const card = document.createElement("div");
      card.className = "cart-item";
      const title = document.createElement("strong");
      title.textContent = item.dishName;
      const detail = document.createElement("span");
      detail.textContent = `ID ${item.dishId} · 数量 ${item.quantity}`;
      card.append(title, detail);
      elements.cartList.append(card);
    });
  }
  elements.cartCount.textContent = String(cart.length);
}

async function handleSocketMessage(event) {
  if (event.data instanceof ArrayBuffer) {
    playPCM16(event.data);
    return;
  }
  const payload = JSON.parse(event.data);
  switch (payload.type) {
    case "session_ready":
      state.sessionId = payload.session_id;
      state.sessionEnded = false;
      elements.modelName.textContent = payload.model;
      elements.voiceName.textContent = `Voice · ${payload.voice}`;
      elements.sessionIdLabel.textContent = `Session · ${payload.session_id.slice(0, 8)}`;
      setConnectionStatus("已连接", "connected");
      setControls(true);
      renderUsageSummary(payload.usage_summary);
      renderSessionMetrics(payload.metrics);
      startMicrophoneCapture();
      loadSessionHistory();
      break;
    case "transcript": upsertTranscript(payload); break;
    case "tool_approval_required": handleToolApproval(payload); break;
    case "tool_start": handleToolStart(payload); break;
    case "tool_end": handleToolEnd(payload); break;
    case "usage": handleUsage(payload); break;
    case "session_summary":
      renderUsageSummary(payload.usage_summary);
      renderSessionMetrics(payload.metrics);
      break;
    case "prompt_updated":
      state.promptSha256 = payload.sha256 || state.promptSha256;
      setPromptStatus(payload.message || "已应用到当前会话");
      break;
    case "prompt_update_deferred":
      setPromptStatus(payload.message || "提示词将在下一次新会话生效");
      break;
    case "prompt_update_error":
      setPromptStatus(payload.message || "当前会话提示词更新失败", true);
      break;
    case "audio_end": setVoiceState("正在聆听", true); break;
    case "audio_interrupted":
      clearPlayback();
      setVoiceState("检测到打断，继续聆听", true);
      break;
    case "turn_complete":
      setVoiceState("正在聆听", true);
      loadSessionHistory();
      break;
    case "error":
      setConnectionStatus("连接错误", "error");
      setVoiceState(payload.message || "发生错误", false);
      break;
    default: break;
  }
}

async function startSession() {
  if (state.started) return;
  if (state.sessionEnded || state.viewingSessionId) resetDisplay();
  state.started = true;
  state.viewingSessionId = null;
  setControls(false);
  elements.startButton.disabled = true;
  elements.stopButton.disabled = false;
  setConnectionStatus("请求麦克风权限");
  setVoiceState("正在准备", true);
  try {
    const selectedDevice = elements.micSelect.value;
    state.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        deviceId: selectedDevice ? { exact: selectedDevice } : undefined,
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    await loadDevices();
    state.audioContext = new AudioContext();
    await state.audioContext.resume();
    state.nextPlayTime = state.audioContext.currentTime;
    const protocol = location.protocol === "https:" ? "wss:" : "ws:";
    const params = collectSessionParams();
    state.socket = new WebSocket(`${protocol}//${location.host}/ws?${params.toString()}`);
    state.socket.binaryType = "arraybuffer";
    state.socket.onmessage = handleSocketMessage;
    state.socket.onopen = () => setConnectionStatus("正在连接模型");
    state.socket.onerror = () => setConnectionStatus("连接错误", "error");
    state.socket.onclose = () => {
      if (state.started) stopSession(false);
    };
  } catch (error) {
    setConnectionStatus("无法启动", "error");
    setVoiceState(error.message || String(error), false);
    await stopSession(false);
  }
}

async function stopSession(notifyServer = true) {
  const socket = state.socket;
  const wasStarted = state.started;
  state.started = false;
  if (notifyServer && socket?.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ type: "stop" }));
  }
  state.processor?.disconnect();
  state.inputSource?.disconnect();
  state.muteGain?.disconnect();
  state.stream?.getTracks().forEach((track) => track.stop());
  clearPlayback();
  if (socket) socket.onclose = null;
  if (socket && socket.readyState < WebSocket.CLOSING) socket.close();
  if (state.audioContext && state.audioContext.state !== "closed") await state.audioContext.close();
  state.socket = null;
  state.stream = null;
  state.audioContext = null;
  state.processor = null;
  state.inputSource = null;
  state.muteGain = null;
  state.sessionEnded = wasStarted || state.sessionEnded;
  setControls(false);
  elements.startButton.disabled = false;
  setConnectionStatus(state.sessionEnded ? "会话已结束" : "未连接");
  setVoiceState("等待开始", false);
  setTimeout(loadSessionHistory, 350);
}

async function newBlankSession() {
  if (state.started) await stopSession(true);
  resetDisplay();
  state.sessionId = null;
  state.sessionEnded = false;
  elements.sessionIdLabel.textContent = "尚未创建会话";
  elements.modelName.textContent = elements.modelSelect.value;
  elements.voiceName.textContent = `Voice · ${elements.voiceSelect.value}`;
  setConnectionStatus("空白会话已就绪");
  setVoiceState("等待开始", false);
}

function formatDate(value) {
  if (!value) return "";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

async function loadSessionHistory() {
  try {
    const response = await fetch("/api/sessions?limit=50");
    const payload = await response.json();
    renderSessionHistory(payload.sessions || []);
  } catch (_) {
    elements.sessionHistoryList.innerHTML = '<div class="history-empty">历史记录加载失败</div>';
  }
}

function renderSessionHistory(sessions) {
  elements.sessionHistoryList.innerHTML = "";
  if (!sessions.length) {
    elements.sessionHistoryList.innerHTML = '<div class="history-empty">还没有保存的会话</div>';
    return;
  }
  sessions.forEach((session) => {
    const item = document.createElement("article");
    item.className = "history-item";
    if (session.status === "active") item.classList.add("active-record");
    const title = document.createElement("h4");
    title.className = "history-item-title";
    title.textContent = session.title;
    const meta = document.createElement("div");
    meta.className = "history-item-meta";
    const metaValues = [
      formatDate(session.started_at),
      session.model,
      session.status,
      `${formatInteger(session.usage_summary?.total_tokens)} Token`,
      formatUsd(session.usage_summary?.cost_usd?.total),
    ];
    metaValues.forEach((value) => {
      const span = document.createElement("span");
      span.textContent = value;
      meta.append(span);
    });
    const actions = document.createElement("div");
    actions.className = "history-actions";
    const viewButton = document.createElement("button");
    viewButton.type = "button";
    viewButton.textContent = "查看";
    viewButton.disabled = state.started || session.status === "active";
    viewButton.onclick = () => viewSavedSession(session.id);
    const deleteButton = document.createElement("button");
    deleteButton.type = "button";
    deleteButton.className = "delete-session-button";
    deleteButton.textContent = "删除";
    deleteButton.disabled = state.started || session.status === "active";
    deleteButton.onclick = () => deleteSavedSession(session.id);
    actions.append(viewButton, deleteButton);
    item.append(title, meta, actions);
    elements.sessionHistoryList.append(item);
  });
}

async function viewSavedSession(sessionId) {
  if (state.started) return;
  const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}`);
  if (!response.ok) return;
  const session = await response.json();
  resetDisplay();
  state.viewingSessionId = session.id;
  state.sessionEnded = true;
  state.sessionId = session.id;
  elements.modelName.textContent = session.model;
  elements.voiceName.textContent = `Voice · ${session.config.voice || "-"}`;
  elements.sessionIdLabel.textContent = `历史 · ${session.id.slice(0, 8)}`;
  session.events.forEach((event) => {
    if (event.type === "transcript") upsertTranscript(event);
    else if (event.type === "tool_approval_required") handleToolApproval(event, true);
    else if (event.type === "tool_start") handleToolStart(event, true);
    else if (event.type === "tool_end") handleToolEnd(event, true);
    else if (event.type === "usage") handleUsage({ usage: event });
  });
  renderUsageSummary(session.usage_summary);
  renderSessionMetrics(session.metrics);
  renderEvaluation(session.evaluation);
  setConnectionStatus("正在查看历史");
  setVoiceState("历史记录只读", false);
}

function renderEvaluation(evaluation) {
  const value = evaluation || {};
  elements.evaluationSection.hidden = false;
  elements.evaluationCorrectness.value = value.correctness || "unknown";
  elements.evaluationRating.value = value.overall_rating == null ? "" : String(value.overall_rating);
  elements.evaluationNotes.value = value.notes || "";
  elements.evaluationStatus.textContent = "";
}

async function saveEvaluation() {
  if (!state.viewingSessionId) return;
  elements.saveEvaluationButton.disabled = true;
  elements.evaluationStatus.textContent = "正在保存…";
  try {
    const response = await fetch(
      `/api/sessions/${encodeURIComponent(state.viewingSessionId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          correctness: elements.evaluationCorrectness.value,
          overall_rating: elements.evaluationRating.value || null,
          notes: elements.evaluationNotes.value.trim(),
        }),
      },
    );
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "保存失败");
    renderEvaluation(payload.evaluation);
    elements.evaluationStatus.textContent = "已保存";
    await loadSessionHistory();
  } catch (error) {
    elements.evaluationStatus.textContent = error.message || "保存失败";
  } finally {
    elements.saveEvaluationButton.disabled = false;
  }
}

async function deleteSavedSession(sessionId) {
  if (!window.confirm("确定删除这条后端会话记录吗？")) return;
  const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}`, { method: "DELETE" });
  if (response.ok && state.viewingSessionId === sessionId) await newBlankSession();
  await loadSessionHistory();
}

async function clearSavedSessions() {
  if (state.started) return;
  if (!window.confirm("确定删除全部已结束的后端会话记录吗？此操作不会删除活动会话。")) return;
  await fetch("/api/sessions", { method: "DELETE" });
  if (state.viewingSessionId) await newBlankSession();
  await loadSessionHistory();
}

elements.startButton.addEventListener("click", startSession);
elements.stopButton.addEventListener("click", () => stopSession(true));
elements.newSessionButton.addEventListener("click", newBlankSession);
elements.refreshHistoryButton.addEventListener("click", loadSessionHistory);
elements.clearHistoryButton.addEventListener("click", clearSavedSessions);
elements.saveEvaluationButton.addEventListener("click", saveEvaluation);
elements.saveAgentPromptButton.addEventListener("click", saveAgentPrompt);
elements.agentPromptInput.addEventListener("input", handleAgentPromptInput);
elements.toolCatalogButton.addEventListener("click", () => {
  elements.toolCatalogDialog.showModal();
  loadToolCatalog();
});
elements.closeToolCatalogButton.addEventListener("click", () => {
  elements.toolCatalogDialog.close();
});
elements.toolCatalogDialog.addEventListener("click", (event) => {
  if (event.target === elements.toolCatalogDialog) elements.toolCatalogDialog.close();
});
elements.modelSelect.addEventListener("change", () => {
  elements.modelName.textContent = elements.modelSelect.value;
});
elements.profileSelect.addEventListener("change", () => {
  state.toolCatalogProfile = null;
  if (elements.toolCatalogDialog.open) loadToolCatalog();
});
elements.voiceSelect.addEventListener("change", () => {
  elements.voiceName.textContent = `Voice · ${elements.voiceSelect.value}`;
});
elements.vadTypeSelect.addEventListener("change", toggleVadFields);
elements.textForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const text = elements.textInput.value.trim();
  if (!text || state.socket?.readyState !== WebSocket.OPEN) return;
  state.socket.send(JSON.stringify({ type: "text", text }));
  elements.textInput.value = "";
});

fetch("/api/health")
  .then((response) => response.json())
  .then((health) => {
    if (Array.isArray(health.available_models)) {
      [...elements.modelSelect.options].forEach((option) => {
        option.hidden = !health.available_models.includes(option.value);
      });
    }
    applyDefaultConfig(health.default_config);
    if (!health.api_key_configured) setConnectionStatus("未配置 API Key", "error");
  })
  .catch(() => setConnectionStatus("后端未就绪", "error"));

toggleVadFields();
loadDevices().catch(() => {});
loadSessionHistory();
loadAgentPrompt();
