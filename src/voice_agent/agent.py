from __future__ import annotations

from typing import Any, Literal

from agents import RunContextWrapper
from agents.realtime import RealtimeAgent, RealtimeModel, RealtimeRunner

from voice_agent.config import Settings
from voice_agent.context import AppContext
from voice_agent.tools import ToolProfile, build_voice_tools


def build_realtime_agent(
    settings: Settings,
    *,
    tool_profile: ToolProfile | None = None,
    prompt_text: str | None = None,
) -> RealtimeAgent[AppContext]:
    profile = tool_profile or settings.tool_profile
    if profile not in {"company", "optimized"}:
        raise ValueError("TOOL_PROFILE 只能是 company 或 optimized")

    base_prompt = prompt_text.strip() if prompt_text is not None else settings.read_prompt()
    if not base_prompt:
        raise ValueError("Agent 提示词不能为空")

    def instructions(
        context: RunContextWrapper[AppContext],
        agent: RealtimeAgent[AppContext],
    ) -> str:
        del agent
        rendered_prompt = base_prompt.replace(
            "{last_order_result}",
            context.context.backend.historical_order_text(),
        )
        return rendered_prompt + context.context.backend.instructions_menu_suffix(
            rendered_prompt
        )

    return RealtimeAgent(
        name="Realtime restaurant ordering assistant",
        instructions=instructions,
        tools=build_voice_tools(profile),
    )


def build_runner(
    settings: Settings,
    *,
    tool_profile: ToolProfile | None = None,
    output_modalities: list[Literal["text", "audio"]] | None = None,
    model_settings: dict[str, Any] | None = None,
    model: RealtimeModel | None = None,
    agent: RealtimeAgent[AppContext] | None = None,
) -> RealtimeRunner:
    profile = tool_profile or settings.tool_profile
    if profile not in {"company", "optimized"}:
        raise ValueError("TOOL_PROFILE 只能是 company 或 optimized")
    starting_agent = agent or build_realtime_agent(settings, tool_profile=profile)
    default_model_settings: dict[str, Any] = {
        "model_name": settings.model,
        "audio": {
            "input": {
                "format": "pcm16",
                # This transcript is only for observability. The realtime model still
                # consumes the original audio end to end.
                "transcription": {
                    "model": "gpt-4o-mini-transcribe",
                    "language": "en",
                },
                "noise_reduction": {"type": "near_field"},
                "turn_detection": {
                    "type": "semantic_vad",
                    "eagerness": "auto",
                    "interrupt_response": True,
                    "create_response": True,
                },
            },
            "output": {
                "format": "pcm16",
                "voice": settings.voice,
            },
        },
        "output_modalities": output_modalities or ["audio"],
        "tool_choice": "auto",
    }

    return RealtimeRunner(
        starting_agent=starting_agent,
        model=model,
        config={
            "model_settings": model_settings or default_model_settings,
            "async_tool_calls": True,
            "tracing_disabled": settings.tracing_disabled,
        },
    )
