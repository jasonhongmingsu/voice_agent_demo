from voice_agent.usage_metering import (
    realtime_usage_payload,
    transcription_usage_payload,
)


def test_realtime_usage_is_split_by_modality_and_cached_tokens() -> None:
    payload = realtime_usage_payload(
        {
            "type": "response.done",
            "response": {
                "id": "resp-1",
                "status": "completed",
                "model": "gpt-realtime-2.1",
                "usage": {
                    "total_tokens": 2550,
                    "input_tokens": 2100,
                    "output_tokens": 450,
                    "input_token_details": {
                        "text_tokens": 100,
                        "audio_tokens": 2000,
                        "image_tokens": 0,
                        "cached_tokens": 500,
                        "cached_tokens_details": {
                            "text_tokens": 100,
                            "audio_tokens": 400,
                            "image_tokens": 0,
                        },
                    },
                    "output_token_details": {
                        "text_tokens": 50,
                        "audio_tokens": 400,
                    },
                },
            },
        },
        configured_model="gpt-realtime-2.1",
    )

    assert payload is not None
    assert payload["tokens"]["total"] == 2550
    assert payload["tokens"]["cached"] == 500
    assert payload["cost"]["input_usd"] == "0.051400000"
    assert payload["cost"]["output_usd"] == "0.026800000"
    assert payload["cost"]["total_usd"] == "0.078200000"
    assert payload["cost"]["is_estimate"] is False
    assert payload["pricing"]["effective_date"] == "2026-07-14"


def test_token_billed_transcription_usage_is_priced_separately() -> None:
    payload = transcription_usage_payload(
        {
            "type": "conversation.item.input_audio_transcription.completed",
            "item_id": "user-1",
            "usage": {
                "type": "tokens",
                "input_tokens": 100,
                "output_tokens": 20,
                "total_tokens": 120,
                "input_token_details": {"audio_tokens": 100},
            },
        },
        configured_model="gpt-4o-mini-transcribe",
    )

    assert payload is not None
    assert payload["tokens"]["total"] == 120
    assert payload["cost"]["transcription_usd"] == "0.000225000"
    assert payload["cost"]["total_usd"] == "0.000225000"


def test_whisper_duration_usage_is_priced_per_minute() -> None:
    payload = transcription_usage_payload(
        {
            "type": "conversation.item.input_audio_transcription.completed",
            "item_id": "user-1",
            "usage": {"type": "duration", "seconds": 30},
        },
        configured_model="whisper-1",
    )

    assert payload is not None
    assert payload["tokens"]["total"] == 0
    assert payload["duration_seconds"] == 30.0
    assert payload["cost"]["transcription_usd"] == "0.003000000"
