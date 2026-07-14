from __future__ import annotations

from pathlib import Path

import pytest

from voice_agent.conversation_store import ConversationStore


def test_conversation_store_persists_session_events(tmp_path: Path) -> None:
    store = ConversationStore(tmp_path / "conversations.sqlite3")
    store.create_session(
        "session-1",
        model="gpt-realtime-2.1",
        tool_profile="optimized",
        config={"voice": "ash"},
    )
    store.record_event(
        "session-1",
        "transcript",
        {"item_id": "user-1", "role": "user", "text": "I'd like"},
    )
    store.record_event(
        "session-1",
        "transcript",
        {
            "item_id": "user-1",
            "role": "user",
            "text": "I'd like two popcorn chicken.",
        },
    )
    store.record_event(
        "session-1",
        "tool_end",
        {
            "event_id": "tool-1",
            "tool": "add_or_update_cart",
            "arguments": {"quantity": 2},
            "output": {"cart": []},
        },
    )
    store.finish_session("session-1")

    summary = store.list_sessions()[0]
    assert summary["title"] == "I'd like two popcorn chicken."
    assert summary["status"] == "ended"
    assert summary["event_count"] == 3

    detail = store.get_session("session-1")
    assert detail is not None
    assert detail["config"] == {"voice": "ash"}
    assert [event["type"] for event in detail["events"]] == [
        "transcript",
        "transcript",
        "tool_end",
    ]


def test_conversation_store_protects_active_session(tmp_path: Path) -> None:
    store = ConversationStore(tmp_path / "conversations.sqlite3")
    store.create_session(
        "session-1",
        model="gpt-realtime-2.1",
        tool_profile="optimized",
        config={},
    )
    with pytest.raises(ValueError, match="活动中"):
        store.delete_session("session-1")

    store.finish_session("session-1")
    assert store.delete_session("session-1") is True
    assert store.get_session("session-1") is None


def test_conversation_store_summarizes_tokens_cost_and_order_metrics(
    tmp_path: Path,
) -> None:
    store = ConversationStore(tmp_path / "conversations.sqlite3")
    store.create_session(
        "session-usage",
        model="gpt-realtime-2.1",
        tool_profile="optimized",
        config={},
    )
    store.record_event(
        "session-usage",
        "transcript",
        {"item_id": "user-1", "role": "user", "text": "Place my order"},
    )
    store.record_event(
        "session-usage",
        "usage",
        {
            "kind": "realtime_response",
            "tokens": {
                "total": 2550,
                "input": 2100,
                "output": 450,
                "cached": 500,
                "input_details": {"text": 100, "audio": 2000, "image": 0},
                "cached_details": {"text": 100, "audio": 400, "image": 0},
                "output_details": {"text": 50, "audio": 400},
            },
            "cost": {
                "input_usd": "0.051400000",
                "output_usd": "0.026800000",
                "transcription_usd": "0",
                "total_usd": "0.078200000",
                "is_estimate": False,
            },
            "pricing": {"effective_date": "2026-07-14"},
        },
    )
    store.record_event(
        "session-usage",
        "usage",
        {
            "kind": "input_transcription",
            "tokens": {"total": 120, "input": 100, "output": 20},
            "cost": {
                "input_usd": "0.000125000",
                "output_usd": "0.000100000",
                "transcription_usd": "0.000225000",
                "total_usd": "0.000225000",
                "is_estimate": False,
            },
            "pricing": {"effective_date": "2026-07-14"},
        },
    )
    store.record_event(
        "session-usage",
        "tool_end",
        {
            "event_id": "tool-1",
            "tool": "place_order",
            "output": {
                "ok": True,
                "order": {
                    "status": "placed",
                    "items": [
                        {"dishName": "Popcorn Chicken", "quantity": 2},
                        {"dishName": "Tea", "quantity": 1},
                    ],
                },
            },
        },
    )
    store.finish_session("session-usage")

    detail = store.get_session("session-usage")
    assert detail is not None
    usage = detail["usage_summary"]
    assert usage["total_tokens"] == 2670
    assert usage["realtime_total_tokens"] == 2550
    assert usage["transcription_total_tokens"] == 120
    assert usage["cached_tokens"] == 500
    assert usage["cost_usd"]["total"] == "0.078425000"
    assert detail["metrics"]["order_completed"] is True
    assert detail["metrics"]["ordered_quantity"] == 3
    assert detail["metrics"]["tool_success_count"] == 1

    assert store.update_session_evaluation(
        "session-usage",
        {"correctness": "correct", "overall_rating": 5, "notes": "ok"},
    )
    assert store.get_session("session-usage")["evaluation"]["overall_rating"] == 5
