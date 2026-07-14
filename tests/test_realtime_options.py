from __future__ import annotations

import pytest

from voice_agent.config import Settings
from voice_agent.realtime_options import RealtimeWebOptions


def test_realtime_web_options_build_model_settings() -> None:
    settings = Settings.load(require_api_key=False)
    options = RealtimeWebOptions.from_query(
        {
            "model": "gpt-realtime-2.1-mini",
            "voice": "marin",
            "speed": "1.2",
            "reasoning_effort": "low",
            "vad_type": "server_vad",
            "threshold": "0.65",
            "silence_duration_ms": "700",
            "idle_timeout_ms": "10000",
            "noise_reduction": "far_field",
            "transcription_language": "zh",
            "tool_choice": "required",
            "parallel_tool_calls": "false",
        },
        settings,
    )

    model_settings = options.to_model_settings()
    assert model_settings["model_name"] == "gpt-realtime-2.1-mini"
    assert model_settings["reasoning"] == {"effort": "low"}
    assert model_settings["audio"]["output"]["voice"] == "marin"
    assert model_settings["audio"]["output"]["speed"] == 1.2
    assert model_settings["audio"]["input"]["turn_detection"] == {
        "type": "server_vad",
        "threshold": 0.65,
        "prefix_padding_ms": 300,
        "silence_duration_ms": 700,
        "interrupt_response": True,
        "create_response": True,
        "idle_timeout_ms": 10000,
    }
    assert model_settings["tool_choice"] == "required"
    assert model_settings["parallel_tool_calls"] is False


def test_realtime_web_options_reject_invalid_speed() -> None:
    settings = Settings.load(require_api_key=False)
    with pytest.raises(ValueError, match="speed"):
        RealtimeWebOptions.from_query({"speed": "2"}, settings)


def test_realtime_web_options_can_disable_observability_features() -> None:
    settings = Settings.load(require_api_key=False)
    options = RealtimeWebOptions.from_query(
        {
            "noise_reduction": "off",
            "transcription_model": "off",
            "output_modality": "text",
        },
        settings,
    )
    model_settings = options.to_model_settings()
    assert model_settings["audio"]["input"]["noise_reduction"] is None
    assert model_settings["audio"]["input"]["transcription"] is None
    assert model_settings["output_modalities"] == ["text"]
