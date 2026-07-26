from __future__ import annotations

import argparse
import asyncio
import base64
import binascii
import hashlib
import hmac
import html
import json
import secrets
import time
from collections import defaultdict, deque
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any
from uuid import uuid4
from urllib.parse import parse_qs, quote

import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

from voice_agent.agent import build_runner
from voice_agent.config import PROJECT_ROOT, Settings
from voice_agent.conversation_store import ConversationStore
from voice_agent.context import AppContext
from voice_agent.realtime_options import (
    AVAILABLE_REALTIME_MODELS,
    AVAILABLE_VOICES,
    RealtimeWebOptions,
)
from voice_agent.restaurant_backend import RestaurantMockBackend
from voice_agent.telemetry import EventLog
from voice_agent.tools import get_tool_catalog
from voice_agent.usage_metering import (
    MeteredOpenAIRealtimeWebSocketModel,
    realtime_usage_payload,
    transcription_usage_payload,
)


WEB_ROOT = PROJECT_ROOT / "web"
_STORES: dict[Path, ConversationStore] = {}
_STORES_LOCK = Lock()
AUTH_COOKIE_NAME = "voice_agent_session"
MAX_LOGIN_ATTEMPTS = 5
LOGIN_ATTEMPT_WINDOW_SECONDS = 300
_FAILED_LOGINS: dict[str, deque[float]] = defaultdict(deque)
_FAILED_LOGINS_LOCK = Lock()


def _auth_configuration_error(settings: Settings) -> str | None:
    if not settings.web_username:
        return "没有配置 WEB_USERNAME"
    if "|" in settings.web_username:
        return "WEB_USERNAME 不能包含竖线字符"
    if len(settings.web_password) < 12:
        return "WEB_PASSWORD 至少需要 12 个字符"
    if len(settings.web_session_secret) < 32:
        return "WEB_SESSION_SECRET 至少需要 32 个字符"
    return None


def _session_signing_key(settings: Settings) -> bytes:
    material = (
        f"{settings.web_username}\0{settings.web_password}\0"
        f"{settings.web_session_secret}"
    )
    return hashlib.sha256(material.encode("utf-8")).digest()


def _create_session_token(settings: Settings) -> str:
    issued_at = int(time.time())
    payload = f"{settings.web_username}|{issued_at}|{secrets.token_urlsafe(12)}"
    encoded = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")
    signature = hmac.new(
        _session_signing_key(settings),
        encoded.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{encoded}.{signature}"


def _valid_session_token(token: str | None, settings: Settings) -> bool:
    if not token or _auth_configuration_error(settings):
        return False
    try:
        encoded, signature = token.rsplit(".", 1)
        expected = hmac.new(
            _session_signing_key(settings),
            encoded.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return False
        payload = base64.urlsafe_b64decode(encoded.encode("ascii")).decode("utf-8")
        username, issued_at_raw, _nonce = payload.split("|", 2)
        issued_at = int(issued_at_raw)
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return False
    now = int(time.time())
    return (
        hmac.compare_digest(username, settings.web_username)
        and issued_at <= now + 60
        and now - issued_at <= settings.web_session_ttl_seconds
    )


def _safe_next_path(value: str | None) -> str:
    if value and value.startswith("/") and not value.startswith("//"):
        return value
    return "/"


def _secure_cookie(request: Request, settings: Settings) -> bool:
    if settings.web_cookie_secure == "true":
        return True
    if settings.web_cookie_secure == "false":
        return False
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",", 1)[0]
    return request.url.scheme == "https" or forwarded_proto.strip() == "https"


def _login_client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _prune_failed_logins(client_key: str, now: float) -> deque[float]:
    attempts = _FAILED_LOGINS[client_key]
    cutoff = now - LOGIN_ATTEMPT_WINDOW_SECONDS
    while attempts and attempts[0] < cutoff:
        attempts.popleft()
    return attempts


def _login_is_rate_limited(client_key: str) -> bool:
    with _FAILED_LOGINS_LOCK:
        return len(_prune_failed_logins(client_key, time.monotonic())) >= MAX_LOGIN_ATTEMPTS


def _record_failed_login(client_key: str) -> None:
    with _FAILED_LOGINS_LOCK:
        _prune_failed_logins(client_key, time.monotonic()).append(time.monotonic())


def _clear_failed_logins(client_key: str) -> None:
    with _FAILED_LOGINS_LOCK:
        _FAILED_LOGINS.pop(client_key, None)


class WebAuthenticationMiddleware(BaseHTTPMiddleware):
    PUBLIC_PATHS = {"/login", "/auth/login", "/healthz"}

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if request.url.path in self.PUBLIC_PATHS:
            return await call_next(request)

        try:
            settings = Settings.load(require_api_key=False)
        except Exception as exc:
            return JSONResponse(
                {"error": f"服务配置无效：{exc}"},
                status_code=503,
            )
        configuration_error = _auth_configuration_error(settings)
        if configuration_error:
            return JSONResponse(
                {"error": f"登录保护尚未正确配置：{configuration_error}"},
                status_code=503,
            )
        if _valid_session_token(request.cookies.get(AUTH_COOKIE_NAME), settings):
            response = await call_next(request)
            if request.url.path in {"/", "/index.html", "/app.js", "/styles.css"}:
                response.headers["Cache-Control"] = "no-store"
            return response
        if request.url.path.startswith("/api/"):
            return JSONResponse({"error": "请先登录"}, status_code=401)
        next_path = quote(_safe_next_path(request.url.path), safe="/")
        return RedirectResponse(f"/login?next={next_path}", status_code=303)


def _conversation_store(settings: Settings) -> ConversationStore:
    path = settings.conversation_db_path.resolve()
    with _STORES_LOCK:
        if path not in _STORES:
            _STORES[path] = ConversationStore(path)
        return _STORES[path]


def _parse_json(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def _validated_agent_prompt(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Agent 提示词必须是文本")
    prompt = value.strip()
    if not prompt:
        raise ValueError("Agent 提示词不能为空")
    return prompt


def _prompt_metadata(settings: Settings, prompt: str) -> dict[str, Any]:
    return {
        "prompt": prompt,
        "path": str(settings.prompt_path),
        "characters": len(prompt),
        "sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
    }


def _save_agent_prompt(settings: Settings, prompt: str) -> dict[str, Any]:
    path = settings.prompt_path
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary_path.write_text(f"{prompt}\n", encoding="utf-8")
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return _prompt_metadata(settings, prompt)


def _transcript_from_item(item: Any) -> tuple[str, str, str] | None:
    if getattr(item, "type", None) != "message":
        return None
    role = getattr(item, "role", "system")
    if role not in {"user", "assistant"}:
        return None
    parts: list[str] = []
    for content in getattr(item, "content", []):
        text = getattr(content, "transcript", None) or getattr(content, "text", None)
        if text:
            parts.append(text)
    rendered = " ".join(parts).strip()
    if not rendered:
        return None
    return getattr(item, "item_id", str(uuid4())), role, rendered


class SessionEventBridge:
    def __init__(
        self,
        sender: "LockedWebSocketSender",
        event_log: EventLog,
        store: ConversationStore,
        session_id: str,
    ) -> None:
        self.sender = sender
        self.event_log = event_log
        self.store = store
        self.session_id = session_id
        self.transcripts: dict[str, str] = {}
        self.approvals: dict[tuple[str, str], deque[str]] = defaultdict(deque)
        self.running_tools: dict[tuple[str, str], deque[str]] = defaultdict(deque)

    async def send(self, event_type: str, **payload: Any) -> None:
        await self.sender.send_json({"type": event_type, **payload})

    async def send_summary(self) -> None:
        summary = self.store.get_session_summary(self.session_id)
        if summary is not None:
            await self.send("session_summary", **summary)

    async def forward_transcript(self, item: Any) -> None:
        transcript = _transcript_from_item(item)
        if transcript is None:
            return
        item_id, role, text = transcript
        if self.transcripts.get(item_id) == text:
            return
        self.transcripts[item_id] = text
        payload = {"item_id": item_id, "role": role, "text": text}
        await self.send("transcript", **payload)
        self.store.record_event(self.session_id, "transcript", payload)
        await self.send_summary()

    @staticmethod
    def signature(tool_name: str, arguments: str) -> tuple[str, str]:
        return tool_name, arguments

    async def forward_events(self, session: Any) -> None:
        async for event in session:
            if event.type == "audio":
                await self.sender.send_bytes(event.audio.data)
            elif event.type == "audio_end":
                await self.send("audio_end", item_id=event.item_id)
            elif event.type == "audio_interrupted":
                await self.send("audio_interrupted", item_id=event.item_id)
                self.store.record_event(
                    self.session_id,
                    "audio_interrupted",
                    {"item_id": event.item_id},
                )
                await self.send_summary()
                self.event_log.record("audio_interrupted", item_id=event.item_id)
            elif event.type == "history_added":
                await self.forward_transcript(event.item)
                self.event_log.record("history_added", item=event.item)
            elif event.type == "history_updated":
                for item in event.history:
                    await self.forward_transcript(item)
            elif event.type == "tool_approval_required":
                tool_name = getattr(event.tool, "name", "unknown")
                signature = self.signature(tool_name, event.arguments)
                self.approvals[signature].append(event.call_id)
                await self.send(
                    "tool_approval_required",
                    event_id=event.call_id,
                    call_id=event.call_id,
                    tool=tool_name,
                    arguments=_parse_json(event.arguments),
                )
                self.store.record_event(
                    self.session_id,
                    "tool_approval_required",
                    {
                        "event_id": event.call_id,
                        "call_id": event.call_id,
                        "tool": tool_name,
                        "arguments": _parse_json(event.arguments),
                    },
                )
                self.event_log.record(
                    "tool_approval_required",
                    call_id=event.call_id,
                    tool=tool_name,
                    arguments=event.arguments,
                )
            elif event.type == "tool_start":
                tool_name = getattr(event.tool, "name", "unknown")
                signature = self.signature(tool_name, event.arguments)
                event_id = (
                    self.approvals[signature].popleft()
                    if self.approvals[signature]
                    else str(uuid4())
                )
                self.running_tools[signature].append(event_id)
                await self.send(
                    "tool_start",
                    event_id=event_id,
                    tool=tool_name,
                    arguments=_parse_json(event.arguments),
                )
                self.store.record_event(
                    self.session_id,
                    "tool_start",
                    {
                        "event_id": event_id,
                        "tool": tool_name,
                        "arguments": _parse_json(event.arguments),
                    },
                )
                self.event_log.record(
                    "tool_started", tool=tool_name, arguments=event.arguments
                )
            elif event.type == "tool_end":
                tool_name = getattr(event.tool, "name", "unknown")
                signature = self.signature(tool_name, event.arguments)
                event_id = (
                    self.running_tools[signature].popleft()
                    if self.running_tools[signature]
                    else str(uuid4())
                )
                output = _parse_json(event.output)
                await self.send(
                    "tool_end",
                    event_id=event_id,
                    tool=tool_name,
                    arguments=_parse_json(event.arguments),
                    output=output,
                )
                self.store.record_event(
                    self.session_id,
                    "tool_end",
                    {
                        "event_id": event_id,
                        "tool": tool_name,
                        "arguments": _parse_json(event.arguments),
                        "output": output,
                    },
                )
                self.event_log.record(
                    "tool_ended",
                    tool=tool_name,
                    arguments=event.arguments,
                    output=event.output,
                )
                await self.send_summary()
            elif event.type == "agent_end":
                await self.send("turn_complete")
                self.store.record_event(self.session_id, "turn_complete", {})
                await self.send_summary()
            elif event.type == "error":
                await self.send("error", message=str(event.error))
                self.store.record_event(
                    self.session_id,
                    "error",
                    {"message": str(event.error)},
                )
                self.event_log.record("session_error", error=event.error)
                await self.send_summary()


class RawRealtimeUsageBridge:
    """Persists server-reported usage and a few lightweight latency markers."""

    def __init__(
        self,
        sender: "LockedWebSocketSender",
        store: ConversationStore,
        session_id: str,
        *,
        model: str,
        transcription_model: str | None,
    ) -> None:
        self.sender = sender
        self.store = store
        self.session_id = session_id
        self.model = model
        self.transcription_model = transcription_model
        self._first_audio_response_ids: set[str] = set()

    async def __call__(self, event: Mapping[str, Any]) -> None:
        usage = realtime_usage_payload(event, configured_model=self.model)
        if usage is None:
            usage = transcription_usage_payload(
                event,
                configured_model=self.transcription_model,
            )
        if usage is not None:
            self.store.record_event(self.session_id, "usage", usage)
            summary = self.store.get_session_summary(self.session_id)
            await self.sender.send_json(
                {
                    "type": "usage",
                    "usage": usage,
                    "usage_summary": (
                        summary["usage_summary"] if summary is not None else None
                    ),
                    "metrics": summary["metrics"] if summary is not None else None,
                }
            )
            return

        event_type = event.get("type")
        if event_type == "input_audio_buffer.speech_stopped":
            self.store.record_event(
                self.session_id,
                "speech_stopped",
                {
                    "item_id": event.get("item_id"),
                    "audio_end_ms": event.get("audio_end_ms"),
                },
            )
        elif event_type == "response.output_audio.delta":
            response_id = str(event.get("response_id") or "unknown")
            if response_id not in self._first_audio_response_ids:
                self._first_audio_response_ids.add(response_id)
                self.store.record_event(
                    self.session_id,
                    "first_output_audio",
                    {
                        "response_id": response_id,
                        "item_id": event.get("item_id"),
                    },
                )


class LockedWebSocketSender:
    """Serialize audio and JSON sends produced by separate Realtime tasks."""

    def __init__(self, websocket: WebSocket) -> None:
        self.websocket = websocket
        self._lock = asyncio.Lock()

    async def send_json(self, payload: dict[str, Any]) -> None:
        async with self._lock:
            await self.websocket.send_json(payload)

    async def send_bytes(self, payload: bytes) -> None:
        async with self._lock:
            await self.websocket.send_bytes(payload)


async def _receive_browser(
    websocket: WebSocket,
    session: Any,
    *,
    sender: LockedWebSocketSender,
    store: ConversationStore,
    session_id: str,
) -> None:
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return
        audio = message.get("bytes")
        if audio:
            await session.send_audio(audio)
            continue
        raw_text = message.get("text")
        if not raw_text:
            continue
        payload = json.loads(raw_text)
        event_type = payload.get("type")
        if event_type == "text":
            text = str(payload.get("text") or "").strip()
            if text:
                await session.send_message(text)
        elif event_type == "approve_tool":
            await session.approve_tool_call(str(payload["call_id"]))
        elif event_type == "reject_tool":
            await session.reject_tool_call(
                str(payload["call_id"]),
                rejection_message="The tester rejected this mock write action.",
            )
        elif event_type == "apply_agent_prompt":
            store.record_event(session_id, "prompt_update_deferred", {})
            await sender.send_json(
                {
                    "type": "prompt_update_deferred",
                    "message": "提示词已保存；当前会话保持原配置，下一次新会话生效",
                }
            )
        elif event_type == "stop":
            return


async def realtime_websocket(websocket: WebSocket) -> None:
    try:
        auth_settings = Settings.load(require_api_key=False)
    except Exception:
        await websocket.close(code=4401)
        return
    if not _valid_session_token(
        websocket.cookies.get(AUTH_COOKIE_NAME),
        auth_settings,
    ):
        await websocket.close(code=4401)
        return
    await websocket.accept()
    receiver: asyncio.Task[None] | None = None
    event_forwarder: asyncio.Task[None] | None = None
    store: ConversationStore | None = None
    session_id: str | None = None
    session_status = "ended"
    try:
        settings = Settings.load()
        options = RealtimeWebOptions.from_query(websocket.query_params, settings)
        settings = replace(settings, model=options.model, voice=options.voice)
        event_log = EventLog(settings.log_dir)
        store = _conversation_store(settings)
        session_id = str(uuid4())
        store.create_session(
            session_id,
            model=options.model,
            tool_profile=options.tool_profile,
            config=options.to_public_dict(),
        )
        context = AppContext(
            backend=RestaurantMockBackend.from_files(
                menu_path=settings.mock_menu_path,
                prompt_path=settings.prompt_path,
                fallback_path=PROJECT_ROOT / "data/mock_menu.example.json",
                menu_seed_text=settings.mock_menu_seed,
                prompt_seed_text=settings.prompt_seed,
            ),
            event_log=event_log,
        )
        sender = LockedWebSocketSender(websocket)
        raw_usage_bridge = RawRealtimeUsageBridge(
            sender,
            store,
            session_id,
            model=options.model,
            transcription_model=options.transcription_model,
        )
        metered_model = MeteredOpenAIRealtimeWebSocketModel(raw_usage_bridge)
        runner = build_runner(
            settings,
            tool_profile=options.tool_profile,
            model_settings=options.to_model_settings(),
            model=metered_model,
        )
        session = await runner.run(context=context, model_config={"api_key": settings.api_key})
        bridge = SessionEventBridge(sender, event_log, store, session_id)

        async with session:
            await bridge.send(
                "session_ready",
                session_id=session_id,
                model=settings.model,
                voice=settings.voice,
                tool_profile=options.tool_profile,
                config=options.to_public_dict(),
                usage_summary=store.get_session_summary(session_id)["usage_summary"],
                metrics=store.get_session_summary(session_id)["metrics"],
            )
            event_log.record(
                "web_session_started",
                session_id=session_id,
                model=settings.model,
                voice=settings.voice,
                tool_profile=options.tool_profile,
                config=options.to_public_dict(),
            )
            receiver = asyncio.create_task(
                _receive_browser(
                    websocket,
                    session,
                    sender=sender,
                    store=store,
                    session_id=session_id,
                )
            )
            event_forwarder = asyncio.create_task(bridge.forward_events(session))
            done, pending = await asyncio.wait(
                {receiver, event_forwarder},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            for task in pending:
                with suppress(asyncio.CancelledError):
                    await task
            for task in done:
                exception = task.exception()
                if exception:
                    raise exception
            event_log.record("web_session_ended")
    except WebSocketDisconnect:
        pass
    except ValueError as exc:
        session_status = "rejected"
        with suppress(Exception):
            await websocket.send_json({"type": "error", "message": str(exc)})
    except Exception as exc:
        session_status = "error"
        with suppress(Exception):
            await websocket.send_json(
                {"type": "error", "message": f"{type(exc).__name__}: {exc}"}
            )
    finally:
        for task in (receiver, event_forwarder):
            if task is not None and not task.done():
                task.cancel()
        if store is not None and session_id is not None:
            with suppress(Exception):
                store.finish_session(session_id, session_status)
        with suppress(Exception):
            await websocket.close()


def _render_login_page(
    settings: Settings | None,
    *,
    error: str = "",
    next_path: str = "/",
) -> HTMLResponse:
    template = (WEB_ROOT / "login.html").read_text(encoding="utf-8")
    configuration_error = (
        _auth_configuration_error(settings)
        if settings is not None
        else "无法读取服务配置"
    )
    rendered = (
        template.replace("{{USERNAME}}", html.escape(settings.web_username if settings else ""))
        .replace("{{NEXT_PATH}}", html.escape(_safe_next_path(next_path), quote=True))
        .replace("{{ERROR}}", html.escape(error))
        .replace(
            "{{CONFIG_ERROR}}",
            html.escape(configuration_error or ""),
        )
    )
    return HTMLResponse(
        rendered,
        status_code=503 if configuration_error else 200,
        headers={"Cache-Control": "no-store"},
    )


async def login_page(request: Request) -> Response:
    try:
        settings = Settings.load(require_api_key=False)
    except Exception:
        settings = None
    if settings and _valid_session_token(
        request.cookies.get(AUTH_COOKIE_NAME),
        settings,
    ):
        return RedirectResponse("/", status_code=303)
    error = "账号或密码不正确" if request.query_params.get("error") else ""
    if request.query_params.get("locked"):
        error = "失败次数过多，请五分钟后再试"
    return _render_login_page(
        settings,
        error=error,
        next_path=request.query_params.get("next", "/"),
    )


async def login_submit(request: Request) -> Response:
    settings = Settings.load(require_api_key=False)
    configuration_error = _auth_configuration_error(settings)
    if configuration_error:
        return _render_login_page(settings)
    client_key = _login_client_key(request)
    if _login_is_rate_limited(client_key):
        return RedirectResponse("/login?locked=1", status_code=303)
    body = await request.body()
    if len(body) > 16_384:
        return JSONResponse({"error": "请求过大"}, status_code=413)
    try:
        form = parse_qs(body.decode("utf-8"), keep_blank_values=True)
    except UnicodeDecodeError:
        form = {}
    username = form.get("username", [""])[0]
    password = form.get("password", [""])[0]
    next_path = _safe_next_path(form.get("next", ["/"])[0])
    authenticated = hmac.compare_digest(username, settings.web_username) and hmac.compare_digest(
        password,
        settings.web_password,
    )
    if not authenticated:
        _record_failed_login(client_key)
        return RedirectResponse(
            f"/login?error=1&next={quote(next_path, safe='/')}",
            status_code=303,
        )
    _clear_failed_logins(client_key)
    response = RedirectResponse(next_path, status_code=303)
    response.set_cookie(
        AUTH_COOKIE_NAME,
        _create_session_token(settings),
        max_age=settings.web_session_ttl_seconds,
        httponly=True,
        secure=_secure_cookie(request, settings),
        samesite="lax",
        path="/",
    )
    return response


async def logout(request: Request) -> Response:
    settings = Settings.load(require_api_key=False)
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(
        AUTH_COOKIE_NAME,
        path="/",
        secure=_secure_cookie(request, settings),
        httponly=True,
        samesite="lax",
    )
    return response


async def public_health(request: Request) -> JSONResponse:
    del request
    return JSONResponse({"status": "ok"})


async def health(request: Request) -> JSONResponse:
    del request
    settings = Settings.load(require_api_key=False)
    defaults = RealtimeWebOptions.from_query({}, settings)
    return JSONResponse(
        {
            "status": "ok",
            "model": settings.model,
            "available_models": list(AVAILABLE_REALTIME_MODELS),
            "available_voices": list(AVAILABLE_VOICES),
            "default_config": defaults.to_public_dict(),
            "default_tool_profile": settings.tool_profile,
            "api_key_configured": bool(settings.api_key),
        }
    )


async def prompt_configuration(request: Request) -> JSONResponse:
    settings = Settings.load(require_api_key=False)
    if request.method == "GET":
        prompt = settings.read_prompt()
        return JSONResponse(_prompt_metadata(settings, prompt))

    try:
        payload = await request.json()
    except (json.JSONDecodeError, ValueError):
        return JSONResponse({"error": "请求内容必须是 JSON"}, status_code=400)
    if not isinstance(payload, dict):
        return JSONResponse({"error": "提示词内容格式错误"}, status_code=400)
    try:
        prompt = _validated_agent_prompt(payload.get("prompt"))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    try:
        return JSONResponse(_save_agent_prompt(settings, prompt))
    except OSError as exc:
        return JSONResponse(
            {
                "error": (
                    f"无法写入提示词文件：{settings.prompt_path}。"
                    "请检查持久磁盘是否已挂载、目录是否可写，并避免把单个文件挂载为只读卷。"
                    f"系统错误：{exc}"
                )
            },
            status_code=500,
        )


async def tools_catalog(request: Request) -> JSONResponse:
    settings = Settings.load(require_api_key=False)
    profile = request.query_params.get("profile", settings.tool_profile).strip().lower()
    if profile not in {"company", "optimized"}:
        return JSONResponse(
            {"error": "profile 只能是 company 或 optimized"},
            status_code=400,
        )
    return JSONResponse(get_tool_catalog(profile))


async def sessions_collection(request: Request) -> JSONResponse:
    settings = Settings.load(require_api_key=False)
    store = _conversation_store(settings)
    if request.method == "DELETE":
        deleted = store.clear_finished_sessions()
        return JSONResponse({"deleted": deleted})
    try:
        limit = max(1, min(int(request.query_params.get("limit", "50")), 200))
    except ValueError:
        return JSONResponse({"error": "limit 必须是整数"}, status_code=400)
    return JSONResponse({"sessions": store.list_sessions(limit=limit)})


async def session_detail(request: Request) -> JSONResponse:
    settings = Settings.load(require_api_key=False)
    store = _conversation_store(settings)
    session_id = request.path_params["session_id"]
    if request.method == "DELETE":
        try:
            deleted = store.delete_session(session_id)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        if not deleted:
            return JSONResponse({"error": "会话不存在"}, status_code=404)
        return JSONResponse({"deleted": True})
    if request.method == "PATCH":
        try:
            payload = await request.json()
        except json.JSONDecodeError:
            return JSONResponse({"error": "请求内容必须是 JSON"}, status_code=400)
        if not isinstance(payload, dict):
            return JSONResponse({"error": "评价内容格式错误"}, status_code=400)
        correctness = payload.get("correctness")
        if correctness not in {None, "correct", "incorrect", "unknown"}:
            return JSONResponse({"error": "正确性选项无效"}, status_code=400)
        rating = payload.get("overall_rating")
        if rating in {"", None}:
            rating = None
        else:
            try:
                rating = int(rating)
            except (TypeError, ValueError):
                return JSONResponse({"error": "体验评分必须是 1 到 5"}, status_code=400)
            if not 1 <= rating <= 5:
                return JSONResponse({"error": "体验评分必须是 1 到 5"}, status_code=400)
        notes = str(payload.get("notes") or "").strip()
        if len(notes) > 1000:
            return JSONResponse({"error": "备注最多 1000 个字符"}, status_code=400)
        evaluation = {
            "correctness": correctness,
            "overall_rating": rating,
            "notes": notes,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if not store.update_session_evaluation(session_id, evaluation):
            return JSONResponse({"error": "会话不存在"}, status_code=404)
        session = store.get_session(session_id)
        return JSONResponse(session)
    session = store.get_session(session_id)
    if session is None:
        return JSONResponse({"error": "会话不存在"}, status_code=404)
    return JSONResponse(session)


app = Starlette(
    debug=False,
    middleware=[Middleware(WebAuthenticationMiddleware)],
    routes=[
        Route("/healthz", public_health),
        Route("/login", login_page, methods=["GET"]),
        Route("/auth/login", login_submit, methods=["POST"]),
        Route("/auth/logout", logout, methods=["POST"]),
        Route("/api/health", health),
        Route(
            "/api/prompt",
            prompt_configuration,
            methods=["GET", "PUT"],
        ),
        Route("/api/tools", tools_catalog, methods=["GET"]),
        Route(
            "/api/sessions",
            sessions_collection,
            methods=["GET", "DELETE"],
        ),
        Route(
            "/api/sessions/{session_id}",
            session_detail,
            methods=["GET", "PATCH", "DELETE"],
        ),
        WebSocketRoute("/ws", realtime_websocket),
        Mount("/", app=StaticFiles(directory=WEB_ROOT, html=True), name="web"),
    ],
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Realtime voice-agent test UI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
