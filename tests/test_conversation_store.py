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
