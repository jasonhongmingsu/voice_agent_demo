from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Mapping

from voice_agent.config import Settings
from voice_agent.tools import ToolProfile


AVAILABLE_REALTIME_MODELS = (
    "gpt-realtime-2.1",
    "gpt-realtime-2.1-mini",
)
AVAILABLE_VOICES = (
    "alloy",
    "ash",
    "ballad",
    "coral",
    "echo",
    "sage",
    "shimmer",
    "verse",
    "marin",
    "cedar",
)
REASONING_EFFORTS = ("minimal", "low", "medium", "high", "xhigh")
TRANSCRIPTION_MODELS = (
    "gpt-4o-mini-transcribe",
    "gpt-4o-transcribe",
    "whisper-1",
)


def _choice(
    query: Mapping[str, str],
    name: str,
    default: str,
    choices: tuple[str, ...],
) -> str:
    value = str(query.get(name, default)).strip()
    if value not in choices:
        raise ValueError(f"{name} 必须是：{', '.join(choices)}")
    return value


def _boolean(query: Mapping[str, str], name: str, default: bool) -> bool:
    raw = str(query.get(name, str(default).lower())).strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} 必须是 true 或 false")


def _number(
    query: Mapping[str, str],
    name: str,
    default: float,
    minimum: float,
    maximum: float,
) -> float:
    try:
        value = float(query.get(name, default))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是数字") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} 必须在 {minimum} 到 {maximum} 之间")
    return value


def _integer(
    query: Mapping[str, str],
    name: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    try:
        value = int(query.get(name, default))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是整数") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} 必须在 {minimum} 到 {maximum} 之间")
    return value


@dataclass(frozen=True, slots=True)
class RealtimeWebOptions:
    model: str
    tool_profile: ToolProfile
    voice: str
    speed: float
    reasoning_effort: str | None
    max_output_tokens: int | str
    output_modality: str
    vad_type: str
    eagerness: str
    threshold: float
    prefix_padding_ms: int
    silence_duration_ms: int
    idle_timeout_ms: int | None
    interrupt_response: bool
    create_response: bool
    noise_reduction: str | None
    transcription_model: str | None
    transcription_language: str | None
    transcription_prompt: str | None
    tool_choice: str
    parallel_tool_calls: bool

    @classmethod
    def from_query(
        cls,
        query: Mapping[str, str],
        settings: Settings,
    ) -> "RealtimeWebOptions":
        default_model = (
            settings.model
            if settings.model in AVAILABLE_REALTIME_MODELS
            else AVAILABLE_REALTIME_MODELS[0]
        )
        default_voice = settings.voice if settings.voice in AVAILABLE_VOICES else "ash"
        reasoning = str(query.get("reasoning_effort", "default")).strip()
        if reasoning == "default":
            reasoning_effort = None
        elif reasoning in REASONING_EFFORTS:
            reasoning_effort = reasoning
        else:
            raise ValueError(
                "reasoning_effort 必须是 default、minimal、low、medium、high 或 xhigh"
            )

        raw_max_tokens = str(query.get("max_output_tokens", "inf")).strip().lower()
        if raw_max_tokens == "inf":
            max_output_tokens: int | str = "inf"
        else:
            try:
                max_output_tokens = int(raw_max_tokens)
            except ValueError as exc:
                raise ValueError("max_output_tokens 必须是 1-4096 或 inf") from exc
            if not 1 <= max_output_tokens <= 4096:
                raise ValueError("max_output_tokens 必须是 1-4096 或 inf")

        raw_idle_timeout = str(query.get("idle_timeout_ms", "off")).strip().lower()
        if raw_idle_timeout in {"", "off", "none", "null"}:
            idle_timeout_ms = None
        else:
            try:
                idle_timeout_ms = int(raw_idle_timeout)
            except ValueError as exc:
                raise ValueError("idle_timeout_ms 必须是 off 或 5000-30000") from exc
            if not 5000 <= idle_timeout_ms <= 30000:
                raise ValueError("idle_timeout_ms 必须是 off 或 5000-30000")

        raw_noise = str(query.get("noise_reduction", "near_field")).strip()
        if raw_noise == "off":
            noise_reduction = None
        elif raw_noise in {"near_field", "far_field"}:
            noise_reduction = raw_noise
        else:
            raise ValueError("noise_reduction 必须是 near_field、far_field 或 off")

        raw_transcription = str(
            query.get("transcription_model", "gpt-4o-mini-transcribe")
        ).strip()
        if raw_transcription == "off":
            transcription_model = None
        elif raw_transcription in TRANSCRIPTION_MODELS:
            transcription_model = raw_transcription
        else:
            raise ValueError(
                "transcription_model 必须是 gpt-4o-mini-transcribe、"
                "gpt-4o-transcribe、whisper-1 或 off"
            )

        raw_language = str(query.get("transcription_language", "en")).strip()
        if raw_language.lower() in {"", "auto"}:
            transcription_language = None
        elif len(raw_language) <= 16 and all(
            character.isalnum() or character in {"-", "_"}
            for character in raw_language
        ):
            transcription_language = raw_language
        else:
            raise ValueError("transcription_language 必须是简短语言代码或 auto")

        transcription_prompt = str(query.get("transcription_prompt", "")).strip() or None
        if transcription_prompt and len(transcription_prompt) > 500:
            raise ValueError("transcription_prompt 最多 500 个字符")

        return cls(
            model=_choice(
                query,
                "model",
                default_model,
                AVAILABLE_REALTIME_MODELS,
            ),
            tool_profile=_choice(
                query,
                "profile",
                settings.tool_profile,
                ("company", "optimized"),
            ),  # type: ignore[arg-type]
            voice=_choice(query, "voice", default_voice, AVAILABLE_VOICES),
            speed=_number(query, "speed", 1.0, 0.25, 1.5),
            reasoning_effort=reasoning_effort,
            max_output_tokens=max_output_tokens,
            output_modality=_choice(
                query,
                "output_modality",
                "audio",
                ("audio", "text"),
            ),
            vad_type=_choice(
                query,
                "vad_type",
                "semantic_vad",
                ("semantic_vad", "server_vad"),
            ),
            eagerness=_choice(
                query,
                "eagerness",
                "auto",
                ("auto", "low", "medium", "high"),
            ),
            threshold=_number(query, "threshold", 0.5, 0.0, 1.0),
            prefix_padding_ms=_integer(query, "prefix_padding_ms", 300, 0, 5000),
            silence_duration_ms=_integer(
                query,
                "silence_duration_ms",
                500,
                100,
                5000,
            ),
            idle_timeout_ms=idle_timeout_ms,
            interrupt_response=_boolean(query, "interrupt_response", True),
            create_response=_boolean(query, "create_response", True),
            noise_reduction=noise_reduction,
            transcription_model=transcription_model,
            transcription_language=transcription_language,
            transcription_prompt=transcription_prompt,
            tool_choice=_choice(
                query,
                "tool_choice",
                "auto",
                ("auto", "none", "required"),
            ),
            parallel_tool_calls=_boolean(query, "parallel_tool_calls", True),
        )

    def to_public_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_model_settings(self) -> dict[str, Any]:
        transcription: dict[str, Any] | None = None
        if self.transcription_model:
            transcription = {"model": self.transcription_model}
            if self.transcription_language:
                transcription["language"] = self.transcription_language
            if self.transcription_prompt:
                transcription["prompt"] = self.transcription_prompt

        if self.vad_type == "semantic_vad":
            turn_detection: dict[str, Any] = {
                "type": "semantic_vad",
                "eagerness": self.eagerness,
                "interrupt_response": self.interrupt_response,
                "create_response": self.create_response,
            }
        else:
            turn_detection = {
                "type": "server_vad",
                "threshold": self.threshold,
                "prefix_padding_ms": self.prefix_padding_ms,
                "silence_duration_ms": self.silence_duration_ms,
                "interrupt_response": self.interrupt_response,
                "create_response": self.create_response,
            }
            if self.idle_timeout_ms is not None:
                turn_detection["idle_timeout_ms"] = self.idle_timeout_ms

        settings: dict[str, Any] = {
            "model_name": self.model,
            "audio": {
                "input": {
                    "format": "pcm16",
                    "transcription": transcription,
                    "noise_reduction": (
                        {"type": self.noise_reduction}
                        if self.noise_reduction
                        else None
                    ),
                    "turn_detection": turn_detection,
                },
                "output": {
                    "format": "pcm16",
                    "voice": self.voice,
                    "speed": self.speed,
                },
            },
            "output_modalities": [self.output_modality],
            "max_output_tokens": self.max_output_tokens,
            "tool_choice": self.tool_choice,
            "parallel_tool_calls": self.parallel_tool_calls,
        }
        if self.reasoning_effort:
            settings["reasoning"] = {"effort": self.reasoning_effort}
        return settings
