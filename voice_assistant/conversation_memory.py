"""Short-Term Conversational Context & Approved Long-Term SQLite Memory for JARVIS AI."""

from __future__ import annotations

import re
from typing import Any

from backend.database.db import Database
from voice_assistant.memory import PersonalMemoryManager

_PRONOUN_FOLLOWUP_RE = re.compile(
    r"\b(?:it|its|that|this|those|them|one|simple\s+words|simpler|elaborate|more\s+details)\b",
    flags=re.IGNORECASE,
)


class ConversationMemoryManager(PersonalMemoryManager):
    """
    Combines SQLite long-term approved preferences ('Sir', regular YouTube, voice, language,
    preferred apps, response length) with short-term pronoun/topic resolution.
    Never saves passwords, API keys, banking details, or credentials.
    """

    def __init__(self, db: Database) -> None:
        super().__init__(db)

    def ensure_defaults(self) -> None:
        existing = {m["mem_key"]: m["mem_value"] for m in self.db.list_memories()}
        defaults = {
            "user_name": "Sir",
            "preferred_video_platform": "youtube",
        }
        for key, val in defaults.items():
            if key not in existing:
                cat = "profile" if key == "user_name" else "preference"
                self.db.upsert_memory(key, cat, val)

    def get_recent_turns(self, limit: int = 6) -> list[dict[str, Any]]:
        return self.db.get_voice_history(limit=limit)

    def resolve_followup_prompt(self, user_prompt: str, recent_turns: list[dict[str, Any]] | None = None) -> str:
        """
        If the user asks a pronoun-based follow-up ('How many pins does it have?',
        'Explain it in simple words'), enrich the prompt with the prior topic cleanly.
        """
        text = (user_prompt or "").strip()
        if not text:
            return ""
        turns = recent_turns if recent_turns is not None else self.get_recent_turns(limit=4)
        if not turns or not _PRONOUN_FOLLOWUP_RE.search(text):
            return text

        # Look back for the most recent meaningful user utterance (chronological list from DB is DESC -> grab latest meaningful)
        prev_user = ""
        for t in reversed(turns) if len(turns) > 1 and str(turns[0].get("timestamp", "")) <= str(turns[-1].get("timestamp", "")) else turns:
            cand = str(t.get("transcript") or "").strip()
            if cand and cand.lower() != text.lower():
                prev_user = cand
                break
        if not prev_user:
            return text
        return f"{text} (Context from previous question: '{prev_user}')"

    def build_memory_summary(self) -> str:
        self.ensure_defaults()
        items = self.db.list_memories()
        return "; ".join(f"{m['mem_key']}={m['mem_value']}" for m in items if m.get("mem_value"))
