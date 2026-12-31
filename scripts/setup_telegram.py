"""Interactive Local Telegram Bot Onboarding Utility for JARVIS AI.

Security guarantees (Phase 23):
  - Hidden getpass() token entry in terminal (never sent via AI chat or printed).
  - Strictly validates private chat index bounds before persisting.
  - Wraps all API / HTTP errors through secret redaction so tokens/URLs never leak.
"""

from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path
from typing import Any


def _consume_masked_char(ch: str, chars: list[str], read_extra: Any) -> bool:
    """Process one keystroke during masked Windows console input; return True on Enter."""
    if ch in ("\r", "\n"):
        sys.stdout.write("\n")
        sys.stdout.flush()
        return True
    if ch == "\x03":
        raise KeyboardInterrupt
    if ch in ("\b", "\x7f"):
        if chars:
            chars.pop()
            sys.stdout.write("\b \b")
            sys.stdout.flush()
        return False
    if ch in ("\x00", "\xe0"):
        read_extra()
        return False
    chars.append(ch)
    sys.stdout.write("*")
    sys.stdout.flush()
    return False


def read_masked_token(prompt: str) -> str:
    """Read token with '*' feedback on Windows TTY so users see pasted chars without echoing plaintext."""
    if os.name == "nt" and sys.stdin.isatty():
        import msvcrt

        sys.stdout.write(prompt)
        sys.stdout.flush()
        chars: list[str] = []
        while True:
            if _consume_masked_char(msvcrt.getwch(), chars, msvcrt.getwch):
                break
        return "".join(chars).strip()
    return getpass.getpass(prompt).strip()

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import get_settings
from backend.database.db import Database
from backend.services.env_store import apply_ai_updates_to_settings, mask_api_key, redact_secrets
from voice_assistant.notification_service import TelegramNotificationService


def choose_private_chat(chats: list[dict[str, Any]], raw_choice: str) -> dict[str, Any]:
    """Validate interactive private chat selection safely without IndexError/ValueError."""
    if not chats:
        raise ValueError("No private Telegram chats available to select.")
    cleaned = (raw_choice or "1").strip()
    if not cleaned.isdigit():
        raise ValueError(f"Invalid selection '{cleaned}'. Enter a number between 1 and {len(chats)}.")
    idx = int(cleaned)
    if idx < 1 or idx > len(chats):
        raise ValueError(f"Selection {idx} is out of range (1..{len(chats)}).")
    return chats[idx - 1]


def _print_telegram_status(tg: TelegramNotificationService) -> int:
    snap = tg.status_snapshot()
    print(
        f"Enabled={snap['enabled']} Configured={snap['configured']} "
        f"Token={snap['token_masked']} Chat={snap['chat_id_masked']} Paused={snap['routine_paused']}"
    )
    return 0


def _run_telegram_test(tg: TelegramNotificationService, settings: Any) -> int:
    if not tg.is_configured():
        print("Telegram is not configured in .env yet. Run: .\\.venv\\Scripts\\python.exe scripts\\setup_telegram.py")
        return 1
    apply_ai_updates_to_settings(settings, {"TELEGRAM_ENABLED": "true"})
    tg.settings = settings
    res = tg.send_message_sync(
        "JARVIS AI — SmartRoom Telegram test notification succeeded.",
        category="test",
        severity="info",
        queue_on_failure=False,
    )
    print("TEST_RESULT:", {"ok": res.get("ok"), "reason": res.get("reason")})
    return 0 if res.get("ok") else 2


def _prompt_telegram_token(settings: Any) -> str:
    print("Tip: Characters show as '*' while typing or pasting (right-click or Ctrl+V).")
    token = read_masked_token("1) Paste @BotFather HTTP API token (or Enter to keep existing): ")
    return token or (settings.telegram_bot_token or "").strip()


def _select_chat_interactively(chats: list[dict[str, Any]]) -> dict[str, Any] | None:
    print("3) Detected private Telegram chats:")
    for idx, ch in enumerate(chats, start=1):
        print(f"   [{idx}] {ch.get('first_name')} (@{ch.get('username')}) -> id {mask_api_key(ch['chat_id'])}")

    for _ in range(3):
        pick = input(f"Select chat number [1-{len(chats)}, default 1]: ").strip() or "1"
        try:
            return choose_private_chat(chats, pick)
        except ValueError as exc:
            print("Invalid selection:", exc)
    return None


def _persist_and_verify_telegram(
    tg: TelegramNotificationService,
    settings: Any,
    token: str,
    chat_id: str,
) -> int:
    apply_ai_updates_to_settings(
        settings,
        {
            "TELEGRAM_BOT_TOKEN": token,
            "TELEGRAM_CHAT_ID": chat_id,
            "TELEGRAM_ENABLED": "true",
            "EMERGENCY_ALERTS_ENABLED": "true",
        },
    )
    tg.settings = settings
    res = tg.send_message_sync(
        "JARVIS AI connected to your private Telegram chat! 5-minute IST environmental reports & emergency alerts are now enabled.",
        category="setup_verify",
        severity="info",
        queue_on_failure=False,
    )
    print("Saved credentials securely to .env (never logged). Test send:", bool(res.get("ok")))
    return 0 if res.get("ok") else 2


def main() -> int:
    settings = get_settings()
    db = Database(settings.resolved_db_path)
    tg = TelegramNotificationService(settings, db)

    print("=== JARVIS AI Telegram Smartphone Setup ===")
    if "--status" in sys.argv:
        return _print_telegram_status(tg)
    if "--test" in sys.argv:
        return _run_telegram_test(tg, settings)

    token = _prompt_telegram_token(settings)
    if not token:
        print("No token provided. Exiting without changes.")
        return 1

    print("2) Open Telegram on your phone, search your new bot, and press Start (/start).")
    input("   Press Enter after sending /start to your bot...")

    try:
        chats = tg.fetch_recent_chats_for_setup(token_override=token)
    except Exception as exc:
        print("Setup lookup failed (credentials hidden):", redact_secrets(str(exc), [token]))
        return 1

    if not chats:
        print("No private /start chat found yet. Message the bot first and retry.")
        return 1

    chosen = _select_chat_interactively(chats)
    if chosen is None:
        print("Selection aborted cleanly; no credentials were changed.")
        return 1

    return _persist_and_verify_telegram(tg, settings, token, chosen["chat_id"])


if __name__ == "__main__":
    raise SystemExit(main())
