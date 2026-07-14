from pathlib import Path

from starlette.testclient import TestClient

from voice_agent.config import Settings
from voice_agent.conversation_store import ConversationStore
from voice_agent.web_app import app


def test_health_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "api_key_configured" in response.json()
    assert response.json()["available_models"] == [
        "gpt-realtime-2.1",
        "gpt-realtime-2.1-mini",
    ]
    assert response.json()["default_config"]["vad_type"] == "semantic_vad"


def test_frontend_is_served() -> None:
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "Realtime Voice Lab" in response.text
    assert "gpt-realtime-2.1-mini" in response.text
    assert "高级 Realtime 参数" in response.text
    assert "后端会话记录" in response.text


def test_session_history_endpoints(tmp_path: Path, monkeypatch) -> None:
    database_path = tmp_path / "history.sqlite3"
    monkeypatch.setenv("CONVERSATION_DB_PATH", str(database_path))
    settings = Settings.load(require_api_key=False)
    store = ConversationStore(settings.conversation_db_path)
    store.create_session(
        "saved-session",
        model="gpt-realtime-2.1-mini",
        tool_profile="optimized",
        config={"voice": "marin"},
    )
    store.record_event(
        "saved-session",
        "transcript",
        {"item_id": "u1", "role": "user", "text": "Hello"},
    )
    store.finish_session("saved-session")

    with TestClient(app) as client:
        collection = client.get("/api/sessions")
        detail = client.get("/api/sessions/saved-session")
        deletion = client.delete("/api/sessions/saved-session")

    assert collection.status_code == 200
    assert collection.json()["sessions"][0]["id"] == "saved-session"
    assert detail.status_code == 200
    assert detail.json()["events"][0]["text"] == "Hello"
    assert deletion.status_code == 200
