"""SQLite personal memory helper for natural-language recall, save, forget, and privacy."""

from __future__ import annotations

import re

from backend.database.db import Database


def extract_remember_kv(text: str) -> tuple[str, str] | None:
    """Parse phrases like 'Remember my preferred temperature is 28 degrees'."""
    t = text.strip().rstrip(".?!")
    m = re.match(
        r"^(?:please\s+)?remember(?:\s+that)?\s+(?:my\s+)?(.+?)\s+(?:is|are|=)\s+(.+)$",
        t,
        flags=re.IGNORECASE,
    )
    if m:
        raw_k = re.sub(r"[^a-z0-9_ ]", "", m.group(1).strip().lower()).strip()
        key = raw_k.replace(" ", "_")[:64]
        val = m.group(2).strip()[:240]
        if key and val:
            return key, val
    m2 = re.match(r"^(?:please\s+)?remember(?:\s+that)?\s+(.+)$", t, flags=re.IGNORECASE)
    if m2 and len(m2.group(1).strip()) >= 3:
        note = m2.group(1).strip()
        slug = re.sub(r"[^a-z0-9]+", "_", note.lower()).strip("_")[:32] or "note"
        return f"note_{slug}", note[:240]
    return None


def extract_forget_key(text: str) -> str:
    t = text.strip().rstrip(".?!")
    m = re.match(
        r"^(?:please\s+)?forget(?:\s+about)?\s+(?:my\s+)?(.+)$",
        t,
        flags=re.IGNORECASE,
    )
    if m:
        return re.sub(r"[^a-z0-9_ ]", "", m.group(1).strip().lower()).strip().replace(" ", "_")
    return ""


class PersonalMemoryManager:
    """Safe wrapper over SQLite personal_memories (blocks storing passwords/tokens/audio)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def remember(self, text: str) -> tuple[bool, str]:
        parsed = extract_remember_kv(text)
        if not parsed:
            return False, "Please tell me what to remember, Sir. For example: 'Remember my preferred temperature is 28 degrees.'"
        key, val = parsed
        try:
            self.db.upsert_memory(key, "preference", val)
        except ValueError as exc:
            return False, f"For security I cannot store credentials in memory, Sir: {exc}"
        nice_key = key.replace("_", " ")
        return True, f"Understood, Sir. I will remember your {nice_key} as {val}."

    def recall_all(self) -> str:
        items = [m for m in self.db.list_memories() if str(m.get("mem_value", "")).strip()]
        if not items:
            return "I do not have any saved personal preferences yet, Sir."
        parts = [f"{m['mem_key'].replace('_', ' ')}: {m['mem_value']}" for m in items[:8]]
        return "Here is what I remember, Sir: " + "; ".join(parts) + "."

    def forget(self, text: str) -> tuple[bool, str]:
        key_hint = extract_forget_key(text)
        if not key_hint:
            return False, "Tell me which memory you would like me to forget, Sir."
        for m in self.db.list_memories():
            mk = m["mem_key"].lower()
            mv = str(m["mem_value"]).lower()
            if key_hint == mk or key_hint in mk or key_hint in mv:
                self.db.delete_memory(int(m["id"]))
                return True, f"Forgotten {mk.replace('_', ' ')}, Sir."
        return False, f"I could not find a saved memory matching '{key_hint.replace('_', ' ')}', Sir."

    def clear_history(self) -> str:
        removed = self.db.clear_voice_history()
        return f"Cleared {removed} conversation history entries, Sir."

    def as_context_string(self) -> str:
        return "; ".join(
            f"{m['mem_key']}={m['mem_value']}"
            for m in self.db.list_memories()
            if m.get("mem_value")
        )
