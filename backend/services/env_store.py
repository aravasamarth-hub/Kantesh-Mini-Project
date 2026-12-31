"""Secure local .env credential persistence, masking, and log redaction helpers."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Iterable

if TYPE_CHECKING:
    from backend.config import Settings

# Strictly allowlisted keys editable from the localhost-only AI Engine UI
EDITABLE_AI_ENV_KEYS: dict[str, str] = {
    "GEMINI_API_KEY": "gemini_api_key",
    "GEMINI_MODEL": "gemini_model",
    "GROQ_API_KEY": "groq_api_key",
    "GROQ_MODEL": "groq_model",
    "OPENROUTER_API_KEY": "openrouter_api_key",
    "OPENROUTER_MODEL": "openrouter_model",
    "OPENAI_API_KEY": "openai_api_key",
    "OPENAI_MODEL": "openai_model",
    "OLLAMA_MODEL": "ollama_model",
    "AI_MODE": "ai_mode",
    "AI_PREFERRED_PROVIDER": "ai_preferred_provider",
    "AI_FALLBACK_ENABLED": "ai_fallback_enabled",
    "AI_ALLOW_PAID_FALLBACK": "ai_allow_paid_fallback",
    "TELEGRAM_BOT_TOKEN": "telegram_bot_token",
    "TELEGRAM_CHAT_ID": "telegram_chat_id",
    "TELEGRAM_ENABLED": "telegram_enabled",
    "REPORT_INTERVAL_SECONDS": "report_interval_seconds",
    "EMERGENCY_ALERTS_ENABLED": "emergency_alerts_enabled",
}

SENSITIVE_KEY_NAMES = (
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "TELEGRAM_BOT_TOKEN",
)


def mask_api_key(value: str | None) -> str:
    """Return an irreversible masked preview; never expose raw prefixes/secrets."""
    clean = (value or "").strip()
    if not clean:
        return ""
    if len(clean) >= 12:
        return f"••••••••{clean[-4:]}"
    return "••••••••"


def redact_secrets(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Strip any known API key patterns or active credentials from logs/errors."""
    if not text:
        return text
    out = str(text)
    for sec in extra_secrets:
        s = (sec or "").strip()
        if len(s) >= 6:
            out = out.replace(s, "[REDACTED]")
    # Generic bearer / query-key / token-prefix defenses
    out = re.sub(r"([?&]key=)[^&\s]+", r"\1[REDACTED]", out, flags=re.IGNORECASE)
    out = re.sub(r"(Bearer\s+)[A-Za-z0-9._\-]+", r"\1[REDACTED]", out, flags=re.IGNORECASE)
    out = re.sub(r"\bsk-[A-Za-z0-9_\-]{10,}\b", "[REDACTED]", out)
    out = re.sub(r"\bgsk_[A-Za-z0-9_\-]{10,}\b", "[REDACTED]", out)
    out = re.sub(r"\bsk-or-v1-[A-Za-z0-9_\-]{10,}\b", "[REDACTED]", out)
    out = re.sub(r"\bAIza[A-Za-z0-9_\-]{12,}\b", "[REDACTED]", out)
    out = re.sub(r"\bAQ\.[A-Za-z0-9._\-]{12,}\b", "[REDACTED]", out)
    out = re.sub(r"\b\d{7,12}:[A-Za-z0-9_\-]{20,}\b", "[REDACTED_TG_TOKEN]", out)
    return out


def update_env_file(env_path: Path, updates: dict[str, str]) -> None:
    """
    Safely update only allowlisted keys in a local .env file while preserving
    comments, blank lines, hardware settings, and auth credentials untouched.
    """
    for k, v in updates.items():
        if k not in EDITABLE_AI_ENV_KEYS:
            raise ValueError(f"Key '{k}' is not editable via AI settings.")
        if "\n" in str(v) or "\r" in str(v):
            raise ValueError("Invalid newline character in configuration value.")

    env_path.parent.mkdir(parents=True, exist_ok=True)
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    remaining = {k: str(v).strip() for k, v in updates.items()}
    new_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            new_lines.append(line)
            continue
        key_part = line.split("=", 1)[0].strip()
        if key_part in remaining:
            val = remaining.pop(key_part)
            new_lines.append(f"{key_part}={val}")
        else:
            new_lines.append(line)

    if remaining:
        if new_lines and new_lines[-1].strip() != "":
            new_lines.append("")
        for key_part, val in remaining.items():
            new_lines.append(f"{key_part}={val}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def apply_ai_updates_to_settings(settings: "Settings", updates: dict[str, str]) -> None:
    """Persist allowlisted AI updates to .env and refresh live Settings in memory."""
    env_path = settings.resolved_env_path
    update_env_file(env_path, updates)
    for env_key, raw_val in updates.items():
        attr = EDITABLE_AI_ENV_KEYS[env_key]
        val_str = str(raw_val).strip()
        if attr in ("ai_fallback_enabled", "ai_allow_paid_fallback", "telegram_enabled", "emergency_alerts_enabled"):
            setattr(settings, attr, val_str.lower() in ("1", "true", "yes", "on"))
        elif attr in ("report_interval_seconds",):
            setattr(settings, attr, int(val_str))
        else:
            setattr(settings, attr, val_str)
