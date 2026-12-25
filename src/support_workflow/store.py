from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .models import WorkflowState


class WorkflowStore:
    """SQLite checkpoint store for pause/resume and audit inspection."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS workflows (
                    ticket_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    state_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS processed_actions (
                    idempotency_key TEXT PRIMARY KEY,
                    ticket_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def save(self, state: WorkflowState) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO workflows(ticket_id, status, state_json, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(ticket_id) DO UPDATE SET
                    status=excluded.status,
                    state_json=excluded.state_json,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (state.ticket.ticket_id, state.status.value, json.dumps(state.to_dict())),
            )

    def load(self, ticket_id: str) -> WorkflowState | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT state_json FROM workflows WHERE ticket_id = ?", (ticket_id,)
            ).fetchone()
        return WorkflowState.from_dict(json.loads(row[0])) if row else None

    def claim_action(self, idempotency_key: str, ticket_id: str, action: str) -> bool:
        try:
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO processed_actions(idempotency_key, ticket_id, action) VALUES (?, ?, ?)",
                    (idempotency_key, ticket_id, action),
                )
            return True
        except sqlite3.IntegrityError:
            return False
