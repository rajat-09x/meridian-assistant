"""Durable conversations; only a bounded window is replayed to the model."""

import sqlite3
import time
from datetime import UTC, datetime

from app.db import Database
from app.llm.base import Message
from app.schemas import ChatRequest, ChatResponse, ChatSession, ChatSessionDetail, ChatTurn

SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_sessions (
    customer_id TEXT NOT NULL,
    session_id  TEXT NOT NULL,
    title       TEXT NOT NULL,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL,
    PRIMARY KEY (customer_id, session_id)
);
CREATE TABLE IF NOT EXISTS chat_turns (
    turn_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id TEXT NOT NULL,
    session_id  TEXT NOT NULL,
    message     TEXT NOT NULL,
    reply       TEXT,
    status      TEXT NOT NULL CHECK (status IN ('PENDING', 'COMPLETED', 'INTERRUPTED')),
    created_at  REAL NOT NULL,
    finished_at REAL,
    FOREIGN KEY (customer_id, session_id)
        REFERENCES chat_sessions (customer_id, session_id)
);
CREATE INDEX IF NOT EXISTS ix_chat_sessions_customer
    ON chat_sessions (customer_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS ix_chat_turns_session
    ON chat_turns (customer_id, session_id, turn_id DESC);
"""


class ChatStore:
    def __init__(self, db: Database) -> None:
        self._db = db
        with db.lock:
            db.conn.executescript(SCHEMA)

    def recover(self) -> None:
        """A single-process restart cannot resume an unfinished HTTP/model call."""
        with self._db.lock:
            self._db.conn.execute(
                "UPDATE chat_turns SET status = 'INTERRUPTED', finished_at = ? "
                "WHERE status = 'PENDING'",
                (time.time(),),
            )

    def begin_turn(self, req: ChatRequest) -> int:
        now = time.time()
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO chat_sessions "
                "(customer_id, session_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (customer_id, session_id) DO UPDATE "
                "SET updated_at = excluded.updated_at",
                (req.customer_id, req.session_id, req.message[:80], now, now),
            )
            cur = conn.execute(
                "INSERT INTO chat_turns "
                "(customer_id, session_id, message, status, created_at) "
                "VALUES (?, ?, ?, 'PENDING', ?)",
                (req.customer_id, req.session_id, req.message, now),
            )
            assert cur.lastrowid is not None
            return cur.lastrowid

    def finish_turn(self, turn_id: int, reply: ChatResponse | None) -> None:
        now = time.time()
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE chat_turns SET reply = ?, status = ?, finished_at = ? "
                "WHERE turn_id = ? AND status = 'PENDING'",
                (
                    reply.model_dump_json() if reply else None,
                    "COMPLETED" if reply else "INTERRUPTED",
                    now,
                    turn_id,
                ),
            )
            conn.execute(
                "UPDATE chat_sessions SET updated_at = ? WHERE (customer_id, session_id) = "
                "(SELECT customer_id, session_id FROM chat_turns WHERE turn_id = ?)",
                (now, turn_id),
            )

    def context(self, customer_id: str, session_id: str, max_turns: int = 5) -> list[Message]:
        # Fallbacks remain visible in the transcript but do not teach the model failed answers.
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT message, reply FROM chat_turns WHERE customer_id = ? AND session_id = ? "
                "AND status = 'COMPLETED' AND json_extract(reply, '$.fallback') = 0 "
                "ORDER BY turn_id DESC LIMIT ?",
                (customer_id, session_id, max_turns),
            ).fetchall()
        messages = []
        for row in reversed(rows):
            reply = ChatResponse.model_validate_json(row["reply"])
            messages.extend(
                [
                    Message.user(row["message"]),
                    Message.assistant(
                        reply.model_dump_json(
                            include={"intent", "confidence_score", "suggested_action"}
                        )
                    ),
                ]
            )
        return messages

    def list_sessions(self, customer_id: str, limit: int, offset: int) -> list[ChatSession]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT s.*, (SELECT COUNT(*) FROM chat_turns t WHERE "
                "t.customer_id = s.customer_id AND t.session_id = s.session_id) AS turn_count "
                "FROM chat_sessions s WHERE s.customer_id = ? "
                "ORDER BY s.updated_at DESC, s.session_id LIMIT ? OFFSET ?",
                (customer_id, limit, offset),
            ).fetchall()
        return [_session(row) for row in rows]

    def get_session(
        self, customer_id: str, session_id: str, limit: int, before: int | None = None
    ) -> ChatSessionDetail | None:
        with self._db.lock:
            session = self._db.conn.execute(
                "SELECT s.*, (SELECT COUNT(*) FROM chat_turns t WHERE "
                "t.customer_id = s.customer_id AND t.session_id = s.session_id) AS turn_count "
                "FROM chat_sessions s WHERE customer_id = ? AND session_id = ?",
                (customer_id, session_id),
            ).fetchone()
            if session is None:
                return None
            rows = self._db.conn.execute(
                "SELECT * FROM chat_turns WHERE customer_id = ? AND session_id = ? "
                "AND (? IS NULL OR turn_id < ?) ORDER BY turn_id DESC LIMIT ?",
                (customer_id, session_id, before, before, limit + 1),
            ).fetchall()
        return ChatSessionDetail(
            session=_session(session),
            turns=[
                ChatTurn(
                    turn_id=row["turn_id"],
                    message=row["message"],
                    reply=ChatResponse.model_validate_json(row["reply"]) if row["reply"] else None,
                    status=row["status"],
                    created_at=datetime.fromtimestamp(row["created_at"], UTC),
                    finished_at=(
                        datetime.fromtimestamp(row["finished_at"], UTC)
                        if row["finished_at"] is not None
                        else None
                    ),
                )
                for row in reversed(rows[:limit])
            ],
            has_more=len(rows) > limit,
        )


def _session(row: sqlite3.Row) -> ChatSession:
    return ChatSession(
        customer_id=row["customer_id"],
        session_id=row["session_id"],
        title=row["title"],
        created_at=datetime.fromtimestamp(row["created_at"], UTC),
        updated_at=datetime.fromtimestamp(row["updated_at"], UTC),
        turn_count=row["turn_count"],
    )
