"""Telegram Bot Smartphone Notification Service with Offline Queue & Anti-Secret Redaction.

Privacy & Security Guarantees:
  - Telegram token & chat_id are loaded solely from backend .env / Settings.
  - Masked / omitted from logs, API responses, SQLite logs, and frontend payloads.
  - Incoming remote Telegram hardware commands are strictly DISABLED by default.
  - Queues missed notifications while internet is down and flushes cleanly on reconnect.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

import httpx
import telegram
import telegram.ext as telegram_ext

from backend.config import Settings
from backend.database.db import Database, utc_now_iso
from backend.services.env_store import mask_api_key, redact_secrets

log = logging.getLogger("smartroom.telegram")


class TelegramNotificationService:
    """Thread-safe Telegram Bot notifier using official Bot API over HTTPS."""

    API_BASE = "https://api.telegram.org"

    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self._lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self.routine_paused: bool = False
        self.ptb_version: str = str(getattr(telegram, "__version__", "unknown"))
        self.job_queue_available: bool = hasattr(telegram_ext, "JobQueue")
        self.last_error: str | None = None
        self.last_sent_at: str | None = None
        self.last_category: str | None = None

    def set_routine_paused(self, paused: bool) -> bool:
        """Pause/resume routine 5-min reports ONLY; emergency warnings remain active."""
        self.routine_paused = bool(paused)
        return self.routine_paused

    def build_ptb_bot(self) -> telegram.Bot:
        """Construct an official python-telegram-bot Bot instance using .env token."""
        token = (self.settings.telegram_bot_token or "").strip()
        return telegram.Bot(token=token)

    def is_configured(self) -> bool:
        return bool(
            (self.settings.telegram_bot_token or "").strip()
            and (self.settings.telegram_chat_id or "").strip()
        )

    def is_enabled(self) -> bool:
        return bool(self.settings.telegram_enabled) and self.is_configured()

    def status_snapshot(self) -> dict[str, Any]:
        nst = self.db.get_notification_state()
        pending = self.db.get_pending_notifications(limit=50)
        return {
            "enabled": bool(self.settings.telegram_enabled),
            "routine_paused": self.routine_paused,
            "ptb_version": self.ptb_version,
            "job_queue_available": self.job_queue_available,
            "configured": self.is_configured(),
            "token_masked": mask_api_key(self.settings.telegram_bot_token or ""),
            "chat_id_masked": mask_api_key(self.settings.telegram_chat_id or ""),
            "report_interval_seconds": int(self.settings.report_interval_seconds),
            "emergency_alerts_enabled": bool(self.settings.emergency_alerts_enabled),
            "timezone": self.settings.report_timezone,
            "last_report_bucket": nst.get("last_report_bucket") or "",
            "last_report_ts": nst.get("last_report_ts") or self.last_sent_at or "",
            "missed_report_count": int(nst.get("missed_report_count") or 0),
            "queued_count": len(pending),
            "last_error": self.last_error,
            "inbound_commands_disabled": True,
        }

    def send_message_sync(
        self,
        text: str,
        *,
        category: str = "report",
        severity: str = "info",
        queue_on_failure: bool = True,
        timeout_s: float = 6.0,
    ) -> dict[str, Any]:
        token = (self.settings.telegram_bot_token or "").strip()
        chat_id = (self.settings.telegram_chat_id or "").strip()
        if not self.settings.telegram_enabled:
            return {"ok": False, "queued": False, "reason": "TELEGRAM_ENABLED=false"}
        if not token or not chat_id:
            return {"ok": False, "queued": False, "reason": "TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not configured"}

        url = f"{self.API_BASE}/bot{token}/sendMessage"
        try:
            with httpx.Client(timeout=timeout_s) as client:
                resp = client.post(
                    url,
                    json={
                        "chat_id": chat_id,
                        "text": text[:4000],
                        "disable_web_page_preview": True,
                    },
                )
            if resp.status_code == 200 and resp.json().get("ok"):
                now_iso = utc_now_iso()
                self.last_error = None
                self.last_sent_at = now_iso
                self.last_category = category
                self.db.record_notification(category, severity, "sent", text, "200 OK")
                return {"ok": True, "queued": False, "sent_at": now_iso}
            err_msg = redact_secrets(f"HTTP {resp.status_code}", [token])
            if resp.status_code == 429:
                try:
                    retry_after = int((resp.json().get("parameters") or {}).get("retry_after") or 30)
                except Exception:
                    retry_after = 30
                err_msg = f"HTTP 429 rate limited (retry_after={retry_after}s)"
            self.last_error = err_msg
            if queue_on_failure:
                self.db.enqueue_notification(category, severity, {"text": text})
            self.db.record_notification(category, severity, "failed", text, err_msg)
            return {"ok": False, "queued": queue_on_failure, "reason": err_msg}
        except Exception as exc:
            safe_err = redact_secrets(str(exc), [token])
            safe_err = safe_err.replace(token, "[REDACTED]") if token else safe_err
            log.warning("Telegram send deferred (%s): %s", category, safe_err)
            self.last_error = safe_err
            if queue_on_failure:
                self.db.enqueue_notification(category, severity, {"text": text})
            self.db.record_notification(category, severity, "queued" if queue_on_failure else "failed", text, safe_err)
            return {"ok": False, "queued": queue_on_failure, "reason": safe_err}

    def flush_queue_sync(self, max_items: int = 200) -> dict[str, Any]:
        """Thread-safe queue drain: delivers ALL pending emergencies chronologically before 1 summary."""
        if not self.is_enabled():
            return {"flushed": 0, "remaining": len(self.db.get_pending_notifications(limit=500))}
        if not self._flush_lock.acquire(blocking=False):
            return {"flushed": 0, "remaining": len(self.db.get_pending_notifications(limit=500)), "busy": True}
        try:
            pending = self.db.get_pending_notifications(limit=500)
            if not pending:
                return {"flushed": 0, "remaining": 0}

            report_items = [p for p in pending if p["category"] == "report"]
            other_items = [p for p in pending if p["category"] != "report"]
            sent_ids: list[int] = []

            # Deliver emergencies / urgent alerts in exact chronological order first
            for item in other_items[:max_items]:
                txt = str(item["payload"].get("text", "")).strip()
                if not txt:
                    sent_ids.append(int(item["id"]))
                    continue
                res = self.send_message_sync(
                    f"[Delayed Offline Alert | {item['created_at']}]\n{txt}",
                    category=item["category"],
                    severity=item["severity"],
                    queue_on_failure=False,
                )
                if res.get("ok"):
                    sent_ids.append(int(item["id"]))
                else:
                    self.db.mark_notifications_sent(sent_ids)
                    return {"flushed": len(sent_ids), "remaining": len(pending) - len(sent_ids)}

            # Consolidate ALL missed routine reports into ONE summary message
            if report_items:
                latest_rep = report_items[-1]
                count = len(report_items)
                summary = (
                    f"JARVIS AI — Offline Queue Summary ({count} missed report{'s' if count != 1 else ''})\n"
                    + str(latest_rep["payload"].get("text", ""))
                )
                res = self.send_message_sync(
                    summary, category="report_recovery", severity="info", queue_on_failure=False
                )
                if res.get("ok"):
                    sent_ids.extend(int(r["id"]) for r in report_items)

            self.db.mark_notifications_sent(sent_ids)
            rem = len(self.db.get_pending_notifications(limit=500))
            if rem == 0:
                self.db.update_notification_state(missed_report_count=0)
            return {"flushed": len(sent_ids), "remaining": rem}
        finally:
            self._flush_lock.release()

    def fetch_recent_chats_for_setup(self, token_override: str | None = None) -> list[dict[str, Any]]:
        """Read-only getUpdates call strictly for interactive localhost Chat ID onboarding."""
        tok = (token_override or self.settings.telegram_bot_token or "").strip()
        if not tok:
            raise ValueError("Missing TELEGRAM_BOT_TOKEN.")
        url = f"{self.API_BASE}/bot{tok}/getUpdates"
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.get(url)
            data = resp.json()
        except Exception as exc:
            raise RuntimeError(redact_secrets(str(exc), [tok])) from None
        if resp.status_code != 200 or not data.get("ok"):
            raise RuntimeError(redact_secrets(str(data), [tok]))
        chats: dict[str, dict[str, Any]] = {}
        for upd in data.get("result", []):
            msg = upd.get("message") or upd.get("edited_message") or {}
            chat = msg.get("chat") or {}
            cid = chat.get("id")
            if cid is not None and chat.get("type") == "private":
                chats[str(cid)] = {
                    "chat_id": str(cid),
                    "first_name": chat.get("first_name", ""),
                    "username": chat.get("username", ""),
                    "last_text": str(msg.get("text", ""))[:80],
                }
        return list(chats.values())
