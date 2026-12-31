"""Phase 23 Regression Tests covering Deadlock, Report Accuracy, Guidance, Zero Preservation, Transitions & Safe Startup."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from backend.config import Settings
from backend.database.db import Database
from scripts.jarvis_proc import _is_project_process, inspect_system_state
from scripts.setup_telegram import choose_private_chat
from voice_assistant.ai_engine import AIEngine
from voice_assistant.emergency_manager import EmergencyManager
from voice_assistant.notification_service import TelegramNotificationService
from voice_assistant.report_generator import generate_5min_report, generate_daily_summary_report


def _settings(tmp_path: Path, **overrides) -> Settings:
    envf = tmp_path / ".env"
    envf.write_text("", encoding="utf-8")
    cfg = dict(
        SMARTROOM_MODE="hardware",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "phase23.db"),
        SMARTROOM_SECRET_KEY="p23-secret",
        SMARTROOM_ENV_FILE=str(envf),
        OLLAMA_BASE_URL="http://127.0.0.1:19999",
        TELEGRAM_BOT_TOKEN="999888777:SECRET_TOKEN_XYZ_1234567890",
        TELEGRAM_CHAT_ID="111222333",
        TELEGRAM_ENABLED=True,
        EMERGENCY_ALERTS_ENABLED=True,
        CRITICAL_TEMP_C=38.0,
        MQ2_ALERT_PCT=45.0,
        EMERGENCY_REPEAT_SECONDS=60,
        REPORT_TIMEZONE="Asia/Kolkata",
    )
    cfg.update(overrides)
    return Settings(**cfg)


def test_emergency_acknowledge_no_deadlock_and_state_invariants(tmp_path, monkeypatch):
    sent: list[str] = []
    orig_post = httpx.Client.post

    def fake_post(self, url, **kwargs):
        if "api.telegram.org" in str(url):
            sent.append((kwargs.get("json") or {}).get("text", ""))
            return httpx.Response(200, json={"ok": True, "result": {"message_id": len(sent)}})
        return orig_post(self, url, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", fake_post)

    now_val = [10.0]
    s = _settings(tmp_path)
    db = Database(s.resolved_db_path)
    tg = TelegramNotificationService(s, db)
    em = EmergencyManager(s, db, tg, clock=lambda: now_val[0])
    rules = {"gas_threshold_pct": 45.0}

    # 1. Trigger temp emergency
    snap1 = em.evaluate_state({"temperature_c": 40.1, "esp32_connected": True}, rules)
    assert snap1["emergency_active"] is True
    assert len(sent) == 1

    # 2. Timeout-guarded acknowledge() call MUST NOT deadlock!
    done_ev = threading.Event()
    ack_holder: dict = {}

    def _run_ack():
        ack_holder["res"] = em.acknowledge()
        done_ev.set()

    t = threading.Thread(target=_run_ack)
    t.start()
    assert done_ev.wait(timeout=1.5), "Deadlock detected in EmergencyManager.acknowledge()"
    assert ack_holder["res"]["emergency_acknowledged"] is True
    assert ack_holder["res"]["emergency_active"] is True  # Acknowledge != recovery!

    # 3. Fluctuating reading within SAME hazard category does NOT reset acknowledgement
    now_val[0] = 80.0
    snap_fluct = em.evaluate_state({"temperature_c": 41.4, "esp32_connected": True}, rules)
    assert snap_fluct["emergency_acknowledged"] is True
    assert len(sent) == 1  # Repeat stays suppressed while acknowledged

    # 4. Missing telemetry (ESP32 disconnected -> None) MUST NOT trigger false recovery!
    now_val[0] = 95.0
    snap_offline = em.evaluate_state({"temperature_c": None, "esp32_connected": False}, rules)
    assert snap_offline["emergency_active"] is True
    assert not any("RECOVERED" in m for m in sent)

    # 5. New distinct hazard category (MQ-2) triggers immediate independent alert & evacuation guidance
    now_val[0] = 100.0
    snap_new = em.evaluate_state(
        {"temperature_c": 40.5, "mq2_raw": 2900, "mq2_relative_pct": 70.8, "esp32_connected": True, "uno_connected": False, "actuator_locked": True},
        rules,
    )
    assert snap_new["emergency_acknowledged"] is False
    assert len(sent) == 2
    assert "EVACUATE" in sent[1]
    assert "Inspect room immediately" not in sent[1]
    assert "HARDWARE LOCKED OFF" in sent[1] or "HARDWARE UNAVAILABLE" in sent[1]

    # 6. Restart persistence: new EmergencyManager restores persisted active state from SQLite
    em_restarted = EmergencyManager(s, db, tg, clock=lambda: now_val[0])
    assert em_restarted.active is True
    assert "HIGH_TEMP" in em_restarted.reason


def test_telegram_report_accuracy_transitions_zero_values_and_offline(tmp_path):
    s = _settings(tmp_path)
    db = Database(s.resolved_db_path)

    # Insert ordered telemetry covering 0.0C + motion edge transitions [0, 1, 1, 0, 1, 0] -> 2 events (NOT 3 samples)
    ts_base = datetime(2026, 12, 30, 6, 0, 0, tzinfo=timezone.utc).isoformat()
    for temp, mot in [(0.0, 0), (0.0, 1), (1.0, 1), (1.5, 0), (2.0, 1), (2.0, 0)]:
        db.insert_reading(
            {
                "timestamp": ts_base,
                "mode": "hardware",
                "temperature_c": temp,
                "humidity_pct": 50.0,
                "gas_raw": 500,
                "gas_relative_pct": 12.2,
                "motion_detected": mot,
                "esp32_connected": 1,
            }
        )

    stats = db.get_stats_since("2026-12-30T00:00:00+00:00", mode="hardware")
    assert stats["min_temp"] == 0.0
    assert stats["motion_events"] == 2
    assert stats["motion_samples"] == 3

    # Disconnected ESP32 report: must use ⚪ banner + UNAVAILABLE + UNVERIFIED, and survive None values!
    offline_state = {
        "mode": "hardware",
        "is_simulated": False,
        "esp32_connected": False,
        "uno_connected": False,
        "temperature_c": None,
        "humidity_pct": None,
        "gas_raw": 400,
        "gas_relative_pct": None,  # Explicitly None to verify zero TypeError formatting
        "mq2_raw": None,
        "mq2_relative_pct": None,
        "led_color": "YELLOW",
        "buzzer_mode": "OFF",
        "unacked_alerts": 0,
    }
    rep = generate_5min_report(db, offline_state, now_utc=datetime(2026, 12, 30, 6, 2, 0, tzinfo=timezone.utc))
    assert rep["banner_icon"] == "⚪"
    assert not rep["text"].startswith("🟢 JARVIS AI")
    assert "UNAVAILABLE" in rep["text"]
    assert "🟢 Green LED: UNVERIFIED (ESP32 OFFLINE)" in rep["text"]
    assert "Physical buzzer: UNVERIFIED" in rep["text"]

    # Daily report must preserve 0.0C rather than replacing with N/A
    daily = generate_daily_summary_report(db, offline_state, now_utc=datetime(2026, 12, 30, 6, 2, 0, tzinfo=timezone.utc))
    assert "/ 0.0 /" in daily

    # Simulation mode uses 🔵 banner
    sim_rep = generate_5min_report(db, {**offline_state, "mode": "simulation", "is_simulated": True, "temperature_c": 26.0, "humidity_pct": 50.0, "gas_raw": 600, "gas_relative_pct": 14.6})
    assert sim_rep["banner_icon"] == "🔵"


def test_telegram_setup_chat_validation_and_token_redaction(tmp_path, monkeypatch):
    chats = [
        {"chat_id": "111", "first_name": "Kantesh", "username": "kantesh"},
        {"chat_id": "222", "first_name": "Other", "username": "other"},
    ]
    assert choose_private_chat(chats, "1")["chat_id"] == "111"
    with pytest.raises(ValueError):
        choose_private_chat(chats, "3")
    with pytest.raises(ValueError):
        choose_private_chat(chats, "abc")

    s = _settings(tmp_path)
    db = Database(s.resolved_db_path)
    tg = TelegramNotificationService(s, db)

    def boom_post(self, url, **kwargs):
        raise httpx.ConnectError(f"Failed connecting to https://api.telegram.org/bot{s.telegram_bot_token}/sendMessage")

    monkeypatch.setattr(httpx.Client, "post", boom_post)
    res = tg.send_message_sync("hello", category="test")
    assert res["ok"] is False
    assert s.telegram_bot_token not in str(res["reason"])
    assert s.telegram_bot_token not in str(tg.last_error)


def test_process_identity_ignores_foreign_processes_and_ram_keep_alive():
    class FakeProc:
        def __init__(self, pid, exe, cmdline, cwd):
            self.pid = pid
            self._info = {"exe": exe, "cmdline": cmdline, "cwd": cwd}

        def as_dict(self, attrs=None):
            return self._info

    # Unrelated web app using Python/Node on port 8000 must NEVER be flagged as project-owned!
    foreign = FakeProc(99999, r"C:\Python312\python.exe", ["python.exe", "-m", "http.server", "8000"], r"C:\OtherApp")
    assert _is_project_process(foreign) == (False, None)

    snap = inspect_system_state(port=8000)
    assert snap["health_status"] in ("jarvis_running", "stopped", "foreign_service", "foreign_port_busy")
    assert AIEngine._ram_aware_keep_alive() in ("3m", "45s", "0")


def test_vosk_phonetic_and_spoken_phrases():
    from voice_assistant.command_parser import parse_command

    assert parse_command("what is the time").intent == "tell_time_date"
    assert parse_command("check laptop ram").intent == "laptop_ram"
    assert parse_command("e s p thirty two connection").intent == "query_esp32_status"
    assert parse_command("chuck e s p thirty two connection").intent == "query_esp32_status"
    assert parse_command("check arduino connection").intent == "query_arduino_status"
