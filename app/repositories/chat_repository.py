"""Persist complete chat turns in SQLite."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from pydantic import JsonValue

from app.core.config import CHAT_DB_PATH
from app.schemas.chat import AuditExport, AuditHistoryTurn, Conversation, ConversationSummary, SavedTurn


class ChatRepository:
    def __init__(self, path: Path = CHAT_DB_PATH) -> None:
        self.path = path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    updated_at TEXT NOT NULL,
                    title TEXT
                );
                CREATE TABLE IF NOT EXISTS turns (
                    conversation_id TEXT NOT NULL REFERENCES conversations(id),
                    number INTEGER NOT NULL,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    citations TEXT NOT NULL,
                    PRIMARY KEY (conversation_id, number)
                );
                CREATE TABLE IF NOT EXISTS turn_details (
                    conversation_id TEXT NOT NULL,
                    number INTEGER NOT NULL,
                    details TEXT NOT NULL,
                    PRIMARY KEY (conversation_id, number),
                    FOREIGN KEY (conversation_id, number) REFERENCES turns (conversation_id, number)
                        ON DELETE CASCADE
                );
            """)
            title_column = "SELECT 1 FROM pragma_table_info('conversations') WHERE name = 'title'"
            if connection.execute(title_column).fetchone() is None:
                # Serialize migration of databases created before custom titles existed.
                connection.execute("BEGIN IMMEDIATE")
                if connection.execute(title_column).fetchone() is None:
                    connection.execute("ALTER TABLE conversations ADD COLUMN title TEXT")
                connection.commit()
            yield connection

    def create(self) -> Conversation:
        conversation_id = uuid4().hex
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO conversations (id, updated_at) VALUES (?, ?)",
                (conversation_id, datetime.now(timezone.utc).isoformat()),
            )
        return Conversation(id=conversation_id, title=None, turns=[])

    def list_conversations(self) -> list[ConversationSummary]:
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT c.id, coalesce(c.title, substr(t.question, 1, 80)) AS title
                FROM conversations AS c
                LEFT JOIN turns AS t ON t.conversation_id = c.id AND t.number = 1
                ORDER BY c.updated_at DESC, c.id
            """).fetchall()
        return [ConversationSummary(**dict(row)) for row in rows]

    def get(self, conversation_id: str) -> Conversation | None:
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT c.title, t.number, t.question, t.answer, d.number IS NOT NULL AS has_details
                FROM conversations AS c
                LEFT JOIN turns AS t ON t.conversation_id = c.id
                LEFT JOIN turn_details AS d ON d.conversation_id = t.conversation_id AND d.number = t.number
                WHERE c.id = ?
                ORDER BY t.number
            """, (conversation_id,)).fetchall()
        if not rows:
            return None

        turns = [
            SavedTurn(
                number=row["number"],
                question=row["question"],
                answer=row["answer"],
                has_details=row["has_details"],
            )
            for row in rows
            if row["number"] is not None
        ]
        title = rows[0]["title"] or (turns[0].question[:80] if turns else None)
        return Conversation(id=conversation_id, title=title, turns=turns)

    def get_turn_details(self, conversation_id: str, number: int) -> dict[str, JsonValue] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT details FROM turn_details WHERE conversation_id = ? AND number = ?",
                (conversation_id, number),
            ).fetchone()
        return json.loads(row["details"]) if row is not None else None

    def rename(self, conversation_id: str, title: str) -> bool:
        with self._connect() as connection:
            updated = connection.execute(
                "UPDATE conversations SET title = ? WHERE id = ?", (title, conversation_id)
            )
            return updated.rowcount == 1

    def get_turn_audit(self, conversation_id: str, number: int) -> AuditExport | None:
        conversation = self.get(conversation_id)
        if conversation is None:
            return None
        turn = next((turn for turn in conversation.turns if turn.number == number), None)
        details = self.get_turn_details(conversation_id, number)
        if turn is None or details is None:
            return None
        return AuditExport(
            run_id=details.pop("run_id"),
            started_at=details.pop("started_at"),
            completed_at=details.pop("completed_at"),
            conversation_id=conversation_id,
            turn_number=number,
            question=turn.question,
            answer=turn.answer,
            history=[
                AuditHistoryTurn(question=previous.question, answer=previous.answer)
                for previous in conversation.turns if previous.number < number
            ],
            details=details,
        )

    def delete(self, conversation_id: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM turns WHERE conversation_id = ?", (conversation_id,))
            connection.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    def append(self, conversation_id: str, turn: SavedTurn, details: dict[str, JsonValue]) -> None:
        serialized_details = json.dumps(details, ensure_ascii=False)
        with self._connect() as connection:
            inserted = connection.execute("""
                INSERT INTO turns (conversation_id, number, question, answer, citations)
                SELECT id, ?, ?, ?, '[]' FROM conversations WHERE id = ?
                ON CONFLICT (conversation_id, number) DO NOTHING
            """, (turn.number, turn.question, turn.answer, conversation_id))
            if inserted.rowcount:
                connection.execute(
                    "INSERT INTO turn_details (conversation_id, number, details) VALUES (?, ?, ?)",
                    (conversation_id, turn.number, serialized_details),
                )
                connection.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (datetime.now(timezone.utc).isoformat(), conversation_id),
                )
