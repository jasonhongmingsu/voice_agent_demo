import json
from pathlib import Path

import pytest

from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from voice_agent.config import Settings
from voice_agent.conversation_store import ConversationStore
from voice_agent.web_app import _receive_browser, app

TEST_USERNAME = "voice-tester"
TEST_PASSWORD = "correct-horse-battery-staple"


@pytest.fixture(autouse=True)
def configure_web_auth(monkeypatch) -> None:
    monkeypatch.setenv("WEB_USERNAME", TEST_USERNAME)
    monkeypatch.setenv("WEB_PASSWORD", TEST_PASSWORD)
    monkeypatch.setenv("WEB_SESSION_SECRET", "test-session-secret-with-at-least-32-characters")
    monkeypatch.setenv("WEB_COOKIE_SECURE", "false")


def _login(client: TestClient) -> None:
    response = client.post(
        "/auth/login",
        data={"username": TEST_USERNAME, "password": TEST_PASSWORD, "next": "/"},
        follow_redirects=False,
    )
    assert response.status_code == 303


def test_unauthenticated_requests_are_blocked() -> None:
    with TestClient(app) as client:
        page = client.get("/", follow_redirects=False)
        api = client.get("/api/health")
        health = client.get("/healthz")
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws"):
                pass

    assert page.status_code == 303
    assert page.headers["location"].startswith("/login")
    assert api.status_code == 401
    assert health.status_code == 200
    assert exc_info.value.code == 4401


def test_login_rejects_bad_password_and_sets_secure_session_cookie() -> None:
    with TestClient(app) as client:
        rejected = client.post(
            "/auth/login",
            data={"username": TEST_USERNAME, "password": "wrong-password"},
            follow_redirects=False,
        )
        accepted = client.post(
            "/auth/login",
            data={"username": TEST_USERNAME, "password": TEST_PASSWORD},
            follow_redirects=False,
        )

    assert rejected.status_code == 303
    assert "error=1" in rejected.headers["location"]
    assert accepted.status_code == 303
    cookie = accepted.headers["set-cookie"]
    assert "voice_agent_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie


def test_health_endpoint() -> None:
    with TestClient(app) as client:
        _login(client)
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
        _login(client)
        response = client.get("/")

    assert response.status_code == 200
    assert "Realtime Voice Lab" in response.text
    assert "gpt-realtime-2.1-mini" in response.text
    assert "高级 Realtime 参数" in response.text
    assert "Agent 主提示词" in response.text
    assert "保存并应用提示词" in response.text
    assert "后端会话记录" in response.text


def test_agent_prompt_can_be_loaded_and_saved(
    tmp_path: Path,
    monkeypatch,
) -> None:
    prompt_path = tmp_path / "company_agent.txt"
    prompt_path.write_text("Original agent instructions", encoding="utf-8")
    monkeypatch.setenv("AGENT_PROMPT_FILE", str(prompt_path))

    with TestClient(app) as client:
        _login(client)
        loaded = client.get("/api/prompt")
        saved = client.put(
            "/api/prompt",
            json={"prompt": "Updated ordering instructions"},
        )

    assert loaded.status_code == 200
    assert loaded.json()["prompt"] == "Original agent instructions"
    assert saved.status_code == 200
    assert saved.json()["characters"] == len("Updated ordering instructions")
    assert prompt_path.read_text(encoding="utf-8") == "Updated ordering instructions\n"


def test_cloud_prompt_secret_seeds_missing_prompt_file(
    tmp_path: Path,
    monkeypatch,
) -> None:
    prompt_path = tmp_path / "persistent" / "company_agent.txt"
    monkeypatch.setenv("AGENT_PROMPT_FILE", str(prompt_path))
    monkeypatch.setenv("AGENT_PROMPT_TEXT", "Cloud-only company instructions")

    settings = Settings.load(require_api_key=False)

    assert settings.prompt_path == prompt_path
    assert settings.read_prompt() == "Cloud-only company instructions"
    assert prompt_path.read_text(encoding="utf-8") == "Cloud-only company instructions\n"


@pytest.mark.asyncio
async def test_active_session_applies_updated_agent_prompt(
    tmp_path: Path,
    monkeypatch,
) -> None:
    prompt_path = tmp_path / "company_agent.txt"
    prompt_path.write_text("Original instructions", encoding="utf-8")
    monkeypatch.setenv("AGENT_PROMPT_FILE", str(prompt_path))
    settings = Settings.load(require_api_key=False)
    store = ConversationStore(tmp_path / "prompt-session.sqlite3")
    store.create_session(
        "active-prompt-session",
        model="gpt-realtime-2.1",
        tool_profile="optimized",
        config={},
    )

    class FakeWebSocket:
        def __init__(self) -> None:
            self.messages = iter(
                [
                    {
                        "type": "websocket.receive",
                        "text": json.dumps(
                            {
                                "type": "apply_agent_prompt",
                                "prompt": "Use the newly saved ordering rules",
                            }
                        ),
                    },
                    {
                        "type": "websocket.receive",
                        "text": json.dumps({"type": "stop"}),
                    },
                ]
            )

        async def receive(self):
            return next(self.messages)

    class FakeSession:
        updated_agent = None

        async def update_agent(self, agent):
            self.updated_agent = agent

    class FakeSender:
        def __init__(self) -> None:
            self.messages = []

        async def send_json(self, payload):
            self.messages.append(payload)

    session = FakeSession()
    sender = FakeSender()
    await _receive_browser(
        FakeWebSocket(),
        session,
        settings=settings,
        tool_profile="optimized",
        sender=sender,  # type: ignore[arg-type]
        store=store,
        session_id="active-prompt-session",
    )

    assert session.updated_agent is not None
    assert sender.messages[0]["type"] == "prompt_updated"
    detail = store.get_session("active-prompt-session")
    assert detail is not None
    assert detail["events"][0]["type"] == "prompt_updated"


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
        _login(client)
        collection = client.get("/api/sessions")
        detail = client.get("/api/sessions/saved-session")
        evaluation = client.patch(
            "/api/sessions/saved-session",
            json={
                "correctness": "correct",
                "overall_rating": 5,
                "notes": "tool arguments matched",
            },
        )
        deletion = client.delete("/api/sessions/saved-session")

    assert collection.status_code == 200
    assert collection.json()["sessions"][0]["id"] == "saved-session"
    assert detail.status_code == 200
    assert detail.json()["events"][0]["text"] == "Hello"
    assert detail.json()["usage_summary"]["total_tokens"] == 0
    assert evaluation.status_code == 200
    assert evaluation.json()["evaluation"]["overall_rating"] == 5
    assert deletion.status_code == 200
