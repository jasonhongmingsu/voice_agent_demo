from __future__ import annotations

import argparse
import asyncio
import json
from collections import defaultdict, deque
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from threading import Lock
from typing import Any
from uuid import uuid4

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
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


WEB_ROOT = PROJECT_ROOT / "web"
_STORES: dict[Path, ConversationStore] = {}
_STORES_LOCK = Lock()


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
        websocket: WebSocket,
        event_log: EventLog,
        store: ConversationStore,
        session_id: str,
    ) -> None:
        self.websocket = websocket
        self.event_log = event_log
        self.store = store
        self.session_id = session_id
        self.transcripts: dict[str, str] = {}
        self.approvals: dict[tuple[str, str], deque[str]] = defaultdict(deque)
        self.running_tools: dict[tuple[str, str], deque[str]] = defaultdict(deque)

    async def send(self, event_type: str, **payload: Any) -> None:
        await self.websocket.send_json({"type": event_type, **payload})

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

    @staticmethod
    def signature(tool_name: str, arguments: str) -> tuple[str, str]:
        return tool_name, arguments

    async def forward_events(self, session: Any) -> None:
        async for event in session:
            if event.type == "audio":
                await self.websocket.send_bytes(event.audio.data)
            elif event.type == "audio_end":
                await self.send("audio_end", item_id=event.item_id)
            elif event.type == "audio_interrupted":
                await self.send("audio_interrupted", item_id=event.item_id)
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
            elif event.type == "agent_end":
                await self.send("turn_complete")
                self.store.record_event(self.session_id, "turn_complete", {})
            elif event.type == "error":
                await self.send("error", message=str(event.error))
                self.store.record_event(
                    self.session_id,
                    "error",
                    {"message": str(event.error)},
                )
                self.event_log.record("session_error", error=event.error)


async def _receive_browser(websocket: WebSocket, session: Any) -> None:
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
        elif event_type == "stop":
            return


async def realtime_websocket(websocket: WebSocket) -> None:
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
            backend=RestaurantMockBackend.from_prompt(settings.prompt_path),
            event_log=event_log,
        )
        runner = build_runner(
            settings,
            tool_profile=options.tool_profile,
            model_settings=options.to_model_settings(),
        )
        session = await runner.run(context=context, model_config={"api_key": settings.api_key})
        bridge = SessionEventBridge(websocket, event_log, store, session_id)

        async with session:
            await bridge.send(
                "session_ready",
                session_id=session_id,
                model=settings.model,
                voice=settings.voice,
                tool_profile=options.tool_profile,
                config=options.to_public_dict(),
            )
            event_log.record(
                "web_session_started",
                session_id=session_id,
                model=settings.model,
                voice=settings.voice,
                tool_profile=options.tool_profile,
                config=options.to_public_dict(),
            )
            receiver = asyncio.create_task(_receive_browser(websocket, session))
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
    session = store.get_session(session_id)
    if session is None:
        return JSONResponse({"error": "会话不存在"}, status_code=404)
    return JSONResponse(session)


app = Starlette(
    debug=False,
    routes=[
        Route("/api/health", health),
        Route(
            "/api/sessions",
            sessions_collection,
            methods=["GET", "DELETE"],
        ),
        Route(
            "/api/sessions/{session_id}",
            session_detail,
            methods=["GET", "DELETE"],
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
