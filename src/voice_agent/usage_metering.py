from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Mapping
from decimal import Decimal
from typing import Any

from agents.realtime import OpenAIRealtimeWebSocketModel


PRICE_SNAPSHOT_DATE = "2026-07-14"
PRICE_SNAPSHOT_CURRENCY = "USD"
MILLION = Decimal("1000000")

# USD per one million tokens. Keep this versioned: historical sessions must retain
# the price snapshot that was active when their cost was calculated.
REALTIME_PRICES: dict[str, dict[str, Decimal]] = {
    "gpt-realtime-2.1": {
        "input_text": Decimal("4.00"),
        "input_audio": Decimal("32.00"),
        "input_image": Decimal("5.00"),
        "cached_text": Decimal("0.40"),
        "cached_audio": Decimal("0.40"),
        "cached_image": Decimal("0.50"),
        "output_text": Decimal("24.00"),
        "output_audio": Decimal("64.00"),
    },
    "gpt-realtime-2.1-mini": {
        "input_text": Decimal("0.60"),
        "input_audio": Decimal("10.00"),
        "input_image": Decimal("0.80"),
        "cached_text": Decimal("0.06"),
        "cached_audio": Decimal("0.30"),
        "cached_image": Decimal("0.08"),
        "output_text": Decimal("2.40"),
        "output_audio": Decimal("20.00"),
    },
}

TRANSCRIPTION_TOKEN_PRICES: dict[str, dict[str, Decimal]] = {
    "gpt-4o-mini-transcribe": {
        "input": Decimal("1.25"),
        "output": Decimal("5.00"),
    },
    "gpt-4o-transcribe": {
        "input": Decimal("2.50"),
        "output": Decimal("10.00"),
    },
}
TRANSCRIPTION_MINUTE_PRICES = {"whisper-1": Decimal("0.006")}

RawEventCallback = Callable[[Mapping[str, Any]], Awaitable[None] | None]


def _integer(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _number(value: Any) -> Decimal:
    try:
        return max(Decimal("0"), Decimal(str(value or 0)))
    except Exception:
        return Decimal("0")


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _money(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.000000001")), "f")


def _price_payload(prices: Mapping[str, Decimal], unit: str) -> dict[str, Any]:
    return {
        "effective_date": PRICE_SNAPSHOT_DATE,
        "currency": PRICE_SNAPSHOT_CURRENCY,
        "unit": unit,
        "rates": {key: str(value) for key, value in prices.items()},
    }


def _model_prices(model: str) -> tuple[str, dict[str, Decimal]] | None:
    if model in REALTIME_PRICES:
        return model, REALTIME_PRICES[model]
    for name, prices in REALTIME_PRICES.items():
        if model.startswith(f"{name}-"):
            return name, prices
    return None


def realtime_usage_payload(
    event: Mapping[str, Any],
    *,
    configured_model: str,
) -> dict[str, Any] | None:
    """Normalize and price the official usage object on a Realtime response.done."""

    if event.get("type") != "response.done":
        return None
    response = _mapping(event.get("response"))
    usage = _mapping(response.get("usage"))
    if not usage:
        return None

    model = str(response.get("model") or configured_model)
    resolved = _model_prices(model)
    if resolved is None:
        return None
    priced_model, prices = resolved

    input_details = _mapping(usage.get("input_token_details"))
    output_details = _mapping(usage.get("output_token_details"))
    cached_details = _mapping(input_details.get("cached_tokens_details"))

    input_tokens = _integer(usage.get("input_tokens"))
    output_tokens = _integer(usage.get("output_tokens"))
    total_tokens = _integer(usage.get("total_tokens")) or input_tokens + output_tokens

    input_by_modality = {
        "text": _integer(input_details.get("text_tokens")),
        "audio": _integer(input_details.get("audio_tokens")),
        "image": _integer(input_details.get("image_tokens")),
    }
    output_by_modality = {
        "text": _integer(output_details.get("text_tokens")),
        "audio": _integer(output_details.get("audio_tokens")),
    }
    cached_by_modality = {
        "text": _integer(cached_details.get("text_tokens")),
        "audio": _integer(cached_details.get("audio_tokens")),
        "image": _integer(cached_details.get("image_tokens")),
    }
    cached_tokens = _integer(input_details.get("cached_tokens"))
    classified_cached = sum(cached_by_modality.values())
    unclassified_cached = max(0, cached_tokens - classified_cached)

    # New Realtime responses include a cached modality breakdown. This defensive
    # allocation only handles older/partial payloads and marks cost as estimated.
    remaining_unknown = unclassified_cached
    if remaining_unknown:
        for modality in ("audio", "image", "text"):
            available = max(
                0,
                input_by_modality[modality] - cached_by_modality[modality],
            )
            allocated = min(remaining_unknown, available)
            cached_by_modality[modality] += allocated
            remaining_unknown -= allocated
            if not remaining_unknown:
                break

    input_cost = Decimal("0")
    for modality in ("text", "audio", "image"):
        cached = cached_by_modality[modality]
        uncached = max(0, input_by_modality[modality] - cached)
        input_cost += Decimal(uncached) * prices[f"input_{modality}"] / MILLION
        input_cost += Decimal(cached) * prices[f"cached_{modality}"] / MILLION

    output_cost = Decimal("0")
    for modality in ("text", "audio"):
        output_cost += (
            Decimal(output_by_modality[modality])
            * prices[f"output_{modality}"]
            / MILLION
        )

    return {
        "kind": "realtime_response",
        "source": "reported",
        "response_id": response.get("id") or event.get("event_id"),
        "status": response.get("status"),
        "model": model,
        "priced_model": priced_model,
        "tokens": {
            "total": total_tokens,
            "input": input_tokens,
            "output": output_tokens,
            "input_details": input_by_modality,
            "cached": cached_tokens,
            "cached_details": cached_by_modality,
            "output_details": output_by_modality,
        },
        "cost": {
            "input_usd": _money(input_cost),
            "output_usd": _money(output_cost),
            "transcription_usd": _money(Decimal("0")),
            "total_usd": _money(input_cost + output_cost),
            "is_estimate": bool(unclassified_cached or remaining_unknown),
        },
        "pricing": _price_payload(prices, "USD per 1M tokens"),
    }


def transcription_usage_payload(
    event: Mapping[str, Any],
    *,
    configured_model: str | None,
) -> dict[str, Any] | None:
    """Normalize and price input-transcription usage reported by Realtime."""

    if event.get("type") != "conversation.item.input_audio_transcription.completed":
        return None
    usage = _mapping(event.get("usage"))
    if not usage or not configured_model:
        return None

    item_id = event.get("item_id")
    if configured_model in TRANSCRIPTION_TOKEN_PRICES:
        prices = TRANSCRIPTION_TOKEN_PRICES[configured_model]
        input_tokens = _integer(usage.get("input_tokens"))
        output_tokens = _integer(usage.get("output_tokens"))
        total_tokens = _integer(usage.get("total_tokens")) or input_tokens + output_tokens
        input_details = _mapping(usage.get("input_token_details"))
        input_cost = Decimal(input_tokens) * prices["input"] / MILLION
        output_cost = Decimal(output_tokens) * prices["output"] / MILLION
        total_cost = input_cost + output_cost
        return {
            "kind": "input_transcription",
            "source": "reported",
            "item_id": item_id,
            "model": configured_model,
            "tokens": {
                "total": total_tokens,
                "input": input_tokens,
                "output": output_tokens,
                "input_details": {
                    "text": _integer(input_details.get("text_tokens")),
                    "audio": _integer(input_details.get("audio_tokens")),
                },
            },
            "duration_seconds": None,
            "cost": {
                "input_usd": _money(input_cost),
                "output_usd": _money(output_cost),
                "transcription_usd": _money(total_cost),
                "total_usd": _money(total_cost),
                "is_estimate": False,
            },
            "pricing": _price_payload(prices, "USD per 1M tokens"),
        }

    if configured_model in TRANSCRIPTION_MINUTE_PRICES:
        seconds = _number(usage.get("seconds"))
        rate = TRANSCRIPTION_MINUTE_PRICES[configured_model]
        total_cost = seconds / Decimal("60") * rate
        return {
            "kind": "input_transcription",
            "source": "reported",
            "item_id": item_id,
            "model": configured_model,
            "tokens": {"total": 0, "input": 0, "output": 0},
            "duration_seconds": float(seconds),
            "cost": {
                "input_usd": _money(Decimal("0")),
                "output_usd": _money(Decimal("0")),
                "transcription_usd": _money(total_cost),
                "total_usd": _money(total_cost),
                "is_estimate": False,
            },
            "pricing": _price_payload(
                {"audio_minute": rate},
                "USD per audio minute",
            ),
        }
    return None


class MeteredOpenAIRealtimeWebSocketModel(OpenAIRealtimeWebSocketModel):
    """Expose raw usage events that openai-agents 0.18.x currently normalizes away."""

    def __init__(self, on_raw_event: RawEventCallback) -> None:
        super().__init__()
        self._usage_raw_event_callback = on_raw_event

    async def _handle_ws_event(self, event: Any) -> None:
        if isinstance(event, Mapping):
            try:
                callback_result = self._usage_raw_event_callback(event)
                if inspect.isawaitable(callback_result):
                    await callback_result
            except Exception:
                # Usage observability must never interrupt a live customer call.
                pass
        await super()._handle_ws_event(event)
