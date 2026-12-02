"""Persistent Session State, History Compaction, and Async Memory Consolidation."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .config import CONFIG
from .observability import LOGGER, REDACTOR

try:
    from google.cloud import firestore
except ImportError:  # pragma: no cover
    firestore = None


@dataclass
class ConversationTurn:
    """Represents a single sanitized user or assistant turn."""

    role: str
    content: str
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def estimated_tokens(self) -> int:
        """Approximate token count (~4 chars per token)."""
        return max(1, len(self.content) // 4)


class HistoryCompactor:
    """Prevents context bloat via sliding-window and token-budget compaction.

    Compatible with ADK event compaction patterns: preserves a rolling summary
    of older turns while keeping the most recent turns verbatim.
    """

    def __init__(
        self,
        max_turns: int = CONFIG.max_history_turns,
        max_tokens: int = CONFIG.max_history_tokens,
    ) -> None:
        self.max_turns = max_turns
        self.max_tokens = max_tokens

    def compact(
        self,
        turns: List[ConversationTurn],
        existing_summary: str = "",
    ) -> Dict[str, Any]:
        """Compact conversation history when turn count or token budget is exceeded.

        Args:
            turns: Chronological list of conversation turns.
            existing_summary: Previously compacted summary text.

        Returns:
            Dict containing 'summary' (compacted older context), 'recent_turns'
            (verbatim turns retained within budget), and 'compacted' (bool).
        """
        total_tokens = sum(t.estimated_tokens() for t in turns)
        if len(turns) <= self.max_turns and total_tokens <= self.max_tokens:
            return {
                "summary": existing_summary,
                "recent_turns": turns,
                "compacted": False,
            }

        # Keep the newest turns that fit within both max_turns and max_tokens.
        retained: List[ConversationTurn] = []
        running_tokens = 0
        for turn in reversed(turns):
            turn_tokens = turn.estimated_tokens()
            if (
                len(retained) < self.max_turns
                and running_tokens + turn_tokens <= self.max_tokens
            ):
                retained.append(turn)
                running_tokens += turn_tokens
            else:
                break
        retained.reverse()

        evicted_count = len(turns) - len(retained)
        evicted = turns[:evicted_count]
        evicted_snippets = [
            f"{t.role}: {REDACTOR.redact_text(t.content[:140])}"
            for t in evicted
        ]
        new_summary_block = " | ".join(evicted_snippets)
        combined_summary = (
            f"{existing_summary}\nCompacted earlier turns: {new_summary_block}".strip()
            if existing_summary
            else f"Compacted earlier turns: {new_summary_block}"
        )

        return {
            "summary": combined_summary,
            "recent_turns": retained,
            "compacted": True,
        }


class PersistentSessionStore:
    """Persists multi-turn session state & memory in Firestore or SQLite.

    All content is passed through PIIRedactor before being written to storage.
    """

    def __init__(
        self,
        db_path: str = CONFIG.local_session_db_path,
        use_firestore: bool = CONFIG.enable_firestore_sessions,
    ) -> None:
        self.db_path = db_path
        self.use_firestore = (
            use_firestore and bool(CONFIG.project_id) and firestore is not None
        )
        self._firestore_client = None
        if not self.use_firestore:
            self._init_sqlite()

    def _init_sqlite(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    summary TEXT NOT NULL DEFAULT '',
                    turns_json TEXT NOT NULL DEFAULT '[]',
                    preferences_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _get_firestore(self):
        if self._firestore_client is None and firestore is not None:
            self._firestore_client = firestore.Client(project=CONFIG.project_id)
        return self._firestore_client

    def load_session(self, session_id: str) -> Dict[str, Any]:
        """Load persisted session summary, turns, and user preferences."""
        if self.use_firestore:
            doc = (
                self._get_firestore()
                .collection("travel_concierge_sessions")
                .document(session_id)
                .get()
            )
            if doc.exists:
                return doc.to_dict()
            return {"summary": "", "turns": [], "preferences": {}}

        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT summary, turns_json, preferences_json FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        if not row:
            return {"summary": "", "turns": [], "preferences": {}}
        return {
            "summary": row[0],
            "turns": json.loads(row[1]),
            "preferences": json.loads(row[2]),
        }

    def save_session(
        self,
        session_id: str,
        summary: str,
        turns: List[ConversationTurn],
        preferences: Dict[str, Any],
    ) -> None:
        """Persist PII-scrubbed session state to Firestore or SQLite."""
        safe_summary = REDACTOR.redact_text(summary)
        safe_turns = [
            {
                "role": t.role,
                "content": REDACTOR.redact_text(t.content),
                "timestamp": t.timestamp,
            }
            for t in turns
        ]
        safe_prefs = REDACTOR.redact_payload(preferences)
        updated_at = datetime.now(timezone.utc).isoformat()

        if self.use_firestore:
            (
                self._get_firestore()
                .collection("travel_concierge_sessions")
                .document(session_id)
                .set(
                    {
                        "summary": safe_summary,
                        "turns": safe_turns,
                        "preferences": safe_prefs,
                        "updated_at": updated_at,
                    }
                )
            )
            return

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO sessions (session_id, summary, turns_json, preferences_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    summary=excluded.summary,
                    turns_json=excluded.turns_json,
                    preferences_json=excluded.preferences_json,
                    updated_at=excluded.updated_at
                """,
                (
                    session_id,
                    safe_summary,
                    json.dumps(safe_turns),
                    json.dumps(safe_prefs),
                    updated_at,
                ),
            )
            conn.commit()


class AsyncMemoryManager:
    """Runs memory compaction and persistence asynchronously without blocking UI."""

    def __init__(
        self,
        store: Optional[PersistentSessionStore] = None,
        compactor: Optional[HistoryCompactor] = None,
    ) -> None:
        self.store = store or PersistentSessionStore()
        self.compactor = compactor or HistoryCompactor()
        self._background_tasks: List[asyncio.Task] = []

    async def consolidate_session_async(
        self,
        session_id: str,
        new_turns: List[ConversationTurn],
        extracted_preferences: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Compact history and persist updated preferences off the main thread."""
        state = await asyncio.to_thread(self.store.load_session, session_id)
        existing_turns = [
            ConversationTurn(**t) for t in state.get("turns", [])
        ]
        all_turns = existing_turns + new_turns
        compacted = self.compactor.compact(
            all_turns, existing_summary=state.get("summary", "")
        )
        merged_prefs = {**state.get("preferences", {}), **(extracted_preferences or {})}
        await asyncio.to_thread(
            self.store.save_session,
            session_id,
            compacted["summary"],
            compacted["recent_turns"],
            merged_prefs,
        )
        LOGGER.info(
            "async_memory_consolidated",
            extra={
                "structured_fields": {
                    "session_id": session_id,
                    "compacted": compacted["compacted"],
                    "retained_turns": len(compacted["recent_turns"]),
                }
            },
        )
        return compacted

    def schedule_background_consolidation(
        self,
        session_id: str,
        new_turns: List[ConversationTurn],
        extracted_preferences: Optional[Dict[str, Any]] = None,
    ) -> asyncio.Task:
        """Schedule non-blocking background memory consolidation."""
        task = asyncio.create_task(
            self.consolidate_session_async(
                session_id, new_turns, extracted_preferences
            )
        )
        self._background_tasks.append(task)
        task.add_done_callback(
            lambda t: self._background_tasks.remove(t)
            if t in self._background_tasks
            else None
        )
        return task
