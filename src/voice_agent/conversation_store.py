from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from threading import Lock
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except Exception:
        return Decimal("0")


def _money(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.000000001")), "f")


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


class ConversationStore:
    """Durable local metadata store. Raw microphone and model audio are never saved."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self) -> None:
        with self._lock, self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    status TEXT NOT NULL,
                    model TEXT NOT NULL,
                    tool_profile TEXT NOT NULL,
                    title TEXT,
                    config_json TEXT NOT NULL,
                    evaluation_json TEXT NOT NULL DEFAULT '{}'
                )
                """
            )
            session_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(sessions)").fetchall()
            }
            if "evaluation_json" not in session_columns:
                connection.execute(
                    "ALTER TABLE sessions "
                    "ADD COLUMN evaluation_json TEXT NOT NULL DEFAULT '{}'"
                )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    role TEXT,
                    text TEXT,
                    tool_name TEXT,
                    call_id TEXT,
                    payload_json TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS events_session_idx "
                "ON events(session_id, id)"
            )
            connection.execute(
                """
                UPDATE sessions
                SET status = 'interrupted', ended_at = COALESCE(ended_at, ?)
                WHERE status = 'active'
                """,
                (_now(),),
            )

    def create_session(
        self,
        session_id: str,
        *,
        model: str,
        tool_profile: str,
        config: dict[str, Any],
    ) -> None:
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO sessions (
                    id, started_at, status, model, tool_profile, config_json
                ) VALUES (?, ?, 'active', ?, ?, ?)
                """,
                (session_id, _now(), model, tool_profile, _json(config)),
            )

    def finish_session(self, session_id: str, status: str = "ended") -> None:
        with self._lock, self._connect() as connection:
            connection.execute(
                "UPDATE sessions SET ended_at = ?, status = ? WHERE id = ?",
                (_now(), status, session_id),
            )

    def record_event(
        self,
        session_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        role = payload.get("role")
        text = payload.get("text")
        tool_name = payload.get("tool")
        call_id = payload.get("call_id")
        created_at = _now()
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO events (
                    session_id, created_at, event_type, role, text,
                    tool_name, call_id, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    created_at,
                    event_type,
                    role,
                    text,
                    tool_name,
                    call_id,
                    _json(payload),
                ),
            )
            if event_type == "transcript" and role == "user" and text:
                title = " ".join(str(text).split())[:80]
                connection.execute(
                    """
                    UPDATE sessions
                    SET title = ?
                    WHERE id = ? AND (title IS NULL OR ? LIKE title || '%')
                    """,
                    (title, session_id, title),
                )

    def list_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, self._connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    s.id, s.started_at, s.ended_at, s.status, s.model,
                    s.tool_profile, s.title, s.config_json, s.evaluation_json,
                    COUNT(e.id) AS event_count,
                    MAX(e.created_at) AS last_event_at
                FROM sessions AS s
                LEFT JOIN events AS e ON e.session_id = s.id
                GROUP BY s.id
                ORDER BY s.started_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            session_ids = [row["id"] for row in rows]
            events_by_session: dict[str, list[dict[str, Any]]] = defaultdict(list)
            if session_ids:
                placeholders = ",".join("?" for _ in session_ids)
                event_rows = connection.execute(
                    f"""
                    SELECT session_id, id, created_at, event_type, payload_json
                    FROM events
                    WHERE session_id IN ({placeholders})
                    ORDER BY id ASC
                    """,
                    session_ids,
                ).fetchall()
                for event_row in event_rows:
                    events_by_session[event_row["session_id"]].append(
                        self._event_row(event_row)
                    )

        sessions = [self._session_row(row) for row in rows]
        for session in sessions:
            events = events_by_session[session["id"]]
            session["usage_summary"] = self._usage_summary(events)
            session["metrics"] = self._session_metrics(session, events)
        return sessions

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as connection:
            session_row = connection.execute(
                """
                SELECT
                    s.id, s.started_at, s.ended_at, s.status, s.model,
                    s.tool_profile, s.title, s.config_json, s.evaluation_json,
                    COUNT(e.id) AS event_count,
                    MAX(e.created_at) AS last_event_at
                FROM sessions AS s
                LEFT JOIN events AS e ON e.session_id = s.id
                WHERE s.id = ?
                GROUP BY s.id
                """,
                (session_id,),
            ).fetchone()
            if session_row is None:
                return None
            event_rows = connection.execute(
                """
                SELECT id, created_at, event_type, payload_json
                FROM events
                WHERE session_id = ?
                ORDER BY id ASC
                """,
                (session_id,),
            ).fetchall()

        result = self._session_row(session_row)
        result["events"] = [self._event_row(row) for row in event_rows]
        result["usage_summary"] = self._usage_summary(result["events"])
        result["metrics"] = self._session_metrics(result, result["events"])
        return result

    def get_session_summary(self, session_id: str) -> dict[str, Any] | None:
        session = self.get_session(session_id)
        if session is None:
            return None
        return {
            "session_id": session_id,
            "status": session["status"],
            "usage_summary": session["usage_summary"],
            "metrics": session["metrics"],
            "evaluation": session["evaluation"],
        }

    def update_session_evaluation(
        self,
        session_id: str,
        evaluation: dict[str, Any],
    ) -> bool:
        with self._lock, self._connect() as connection:
            cursor = connection.execute(
                "UPDATE sessions SET evaluation_json = ? WHERE id = ?",
                (_json(evaluation), session_id),
            )
            return cursor.rowcount > 0

    def delete_session(self, session_id: str) -> bool:
        with self._lock, self._connect() as connection:
            row = connection.execute(
                "SELECT status FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if row is None:
                return False
            if row["status"] == "active":
                raise ValueError("活动中的会话不能删除，请先结束会话")
            connection.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            return True

    def clear_finished_sessions(self) -> int:
        with self._lock, self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE status != 'active'"
            )
            return cursor.rowcount

    @staticmethod
    def _session_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "started_at": row["started_at"],
            "ended_at": row["ended_at"],
            "status": row["status"],
            "model": row["model"],
            "tool_profile": row["tool_profile"],
            "title": row["title"] or "未产生用户转写",
            "config": json.loads(row["config_json"]),
            "evaluation": json.loads(row["evaluation_json"] or "{}"),
            "event_count": row["event_count"],
            "last_event_at": row["last_event_at"],
        }

    @staticmethod
    def _event_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "created_at": row["created_at"],
            "type": row["event_type"],
            **json.loads(row["payload_json"]),
        }

    @staticmethod
    def _usage_summary(events: list[dict[str, Any]]) -> dict[str, Any]:
        totals = {
            "total_tokens": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "realtime_total_tokens": 0,
            "realtime_input_tokens": 0,
            "realtime_output_tokens": 0,
            "transcription_total_tokens": 0,
            "transcription_input_tokens": 0,
            "transcription_output_tokens": 0,
            "cached_tokens": 0,
            "realtime_response_count": 0,
            "transcription_count": 0,
        }
        realtime_input_details = {"text": 0, "audio": 0, "image": 0}
        realtime_cached_details = {"text": 0, "audio": 0, "image": 0}
        realtime_output_details = {"text": 0, "audio": 0}
        realtime_input_cost = Decimal("0")
        realtime_output_cost = Decimal("0")
        transcription_cost = Decimal("0")
        total_cost = Decimal("0")
        price_dates: set[str] = set()
        cost_is_estimate = False

        for event in events:
            if event.get("type") != "usage":
                continue
            tokens = event.get("tokens") if isinstance(event.get("tokens"), dict) else {}
            cost = event.get("cost") if isinstance(event.get("cost"), dict) else {}
            kind = event.get("kind")
            total = int(tokens.get("total") or 0)
            input_tokens = int(tokens.get("input") or 0)
            output_tokens = int(tokens.get("output") or 0)
            totals["total_tokens"] += total
            totals["input_tokens"] += input_tokens
            totals["output_tokens"] += output_tokens
            total_cost += _decimal(cost.get("total_usd"))
            cost_is_estimate = cost_is_estimate or bool(cost.get("is_estimate"))
            pricing = event.get("pricing")
            if isinstance(pricing, dict) and pricing.get("effective_date"):
                price_dates.add(str(pricing["effective_date"]))

            if kind == "realtime_response":
                totals["realtime_response_count"] += 1
                totals["realtime_total_tokens"] += total
                totals["realtime_input_tokens"] += input_tokens
                totals["realtime_output_tokens"] += output_tokens
                totals["cached_tokens"] += int(tokens.get("cached") or 0)
                realtime_input_cost += _decimal(cost.get("input_usd"))
                realtime_output_cost += _decimal(cost.get("output_usd"))
                for key in realtime_input_details:
                    realtime_input_details[key] += int(
                        (tokens.get("input_details") or {}).get(key) or 0
                    )
                    realtime_cached_details[key] += int(
                        (tokens.get("cached_details") or {}).get(key) or 0
                    )
                for key in realtime_output_details:
                    realtime_output_details[key] += int(
                        (tokens.get("output_details") or {}).get(key) or 0
                    )
            elif kind == "input_transcription":
                totals["transcription_count"] += 1
                totals["transcription_total_tokens"] += total
                totals["transcription_input_tokens"] += input_tokens
                totals["transcription_output_tokens"] += output_tokens
                transcription_cost += _decimal(cost.get("transcription_usd"))

        cache_denominator = totals["realtime_input_tokens"]
        cache_hit_rate = (
            totals["cached_tokens"] / cache_denominator if cache_denominator else 0.0
        )
        return {
            **totals,
            "realtime_input_details": realtime_input_details,
            "realtime_cached_details": realtime_cached_details,
            "realtime_output_details": realtime_output_details,
            "cache_hit_rate": round(cache_hit_rate, 6),
            "cost_usd": {
                "realtime_input": _money(realtime_input_cost),
                "realtime_output": _money(realtime_output_cost),
                "transcription": _money(transcription_cost),
                "total": _money(total_cost),
                "is_estimate": cost_is_estimate,
            },
            "price_snapshot_dates": sorted(price_dates),
            "has_usage": bool(
                totals["realtime_response_count"] or totals["transcription_count"]
            ),
        }

    @staticmethod
    def _session_metrics(
        session: dict[str, Any],
        events: list[dict[str, Any]],
    ) -> dict[str, Any]:
        user_items: set[str] = set()
        assistant_items: set[str] = set()
        tool_call_count = 0
        tool_failure_count = 0
        interruption_count = 0
        error_count = 0
        order_completed = False
        ordered_item_count = 0
        ordered_quantity = 0
        first_user_at: datetime | None = None
        order_completed_at: datetime | None = None
        pending_speech_stopped_at: datetime | None = None
        response_latencies_ms: list[float] = []

        for event in events:
            event_type = event.get("type")
            created_at = _parse_datetime(event.get("created_at"))
            if event_type == "transcript":
                role = event.get("role")
                item_id = str(event.get("item_id") or event.get("id"))
                if role == "user":
                    user_items.add(item_id)
                    if first_user_at is None:
                        first_user_at = created_at
                elif role == "assistant":
                    assistant_items.add(item_id)
            elif event_type == "tool_end":
                tool_call_count += 1
                output = event.get("output")
                if isinstance(output, dict) and output.get("ok") is False:
                    tool_failure_count += 1
                order = output.get("order") if isinstance(output, dict) else None
                if (
                    event.get("tool") == "place_order"
                    and isinstance(order, dict)
                    and order.get("status") == "placed"
                ):
                    order_completed = True
                    order_completed_at = created_at
                    items = order.get("items")
                    if isinstance(items, list):
                        ordered_item_count = len(items)
                        ordered_quantity = sum(
                            int(item.get("quantity") or 0)
                            for item in items
                            if isinstance(item, dict)
                        )
            elif event_type == "audio_interrupted":
                interruption_count += 1
            elif event_type == "error":
                error_count += 1
            elif event_type == "speech_stopped":
                pending_speech_stopped_at = created_at
            elif event_type == "first_output_audio" and pending_speech_stopped_at:
                if created_at:
                    latency = (created_at - pending_speech_stopped_at).total_seconds() * 1000
                    if latency >= 0:
                        response_latencies_ms.append(latency)
                pending_speech_stopped_at = None

        started_at = _parse_datetime(session.get("started_at"))
        ended_at = _parse_datetime(session.get("ended_at"))
        duration_seconds = None
        if started_at:
            duration_end = ended_at or datetime.now(timezone.utc)
            duration_seconds = max(0.0, (duration_end - started_at).total_seconds())
        order_completion_seconds = None
        if first_user_at and order_completed_at:
            order_completion_seconds = max(
                0.0,
                (order_completed_at - first_user_at).total_seconds(),
            )

        return {
            "duration_seconds": round(duration_seconds, 3) if duration_seconds is not None else None,
            "user_turn_count": len(user_items),
            "assistant_turn_count": len(assistant_items),
            "tool_call_count": tool_call_count,
            "tool_success_count": tool_call_count - tool_failure_count,
            "tool_failure_count": tool_failure_count,
            "interruption_count": interruption_count,
            "error_count": error_count,
            "order_completed": order_completed,
            "ordered_item_count": ordered_item_count,
            "ordered_quantity": ordered_quantity,
            "order_completion_seconds": (
                round(order_completion_seconds, 3)
                if order_completion_seconds is not None
                else None
            ),
            "average_response_latency_ms": (
                round(sum(response_latencies_ms) / len(response_latencies_ms), 1)
                if response_latencies_ms
                else None
            ),
            "response_latency_sample_count": len(response_latencies_ms),
        }
