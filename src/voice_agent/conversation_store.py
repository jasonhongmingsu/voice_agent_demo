from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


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
                    config_json TEXT NOT NULL
                )
                """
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
                    s.tool_profile, s.title, s.config_json,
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
        return [self._session_row(row) for row in rows]

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as connection:
            session_row = connection.execute(
                """
                SELECT
                    s.id, s.started_at, s.ended_at, s.status, s.model,
                    s.tool_profile, s.title, s.config_json,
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
        result["events"] = [
            {
                "id": row["id"],
                "created_at": row["created_at"],
                "type": row["event_type"],
                **json.loads(row["payload_json"]),
            }
            for row in event_rows
        ]
        return result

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
            "event_count": row["event_count"],
            "last_event_at": row["last_event_at"],
        }
