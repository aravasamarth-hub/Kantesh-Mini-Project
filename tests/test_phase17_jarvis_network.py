"""Phase 17 comprehensive automated tests for JARVIS AI Network, Telegram 5-Min IST Scheduler, Emergency, Safety & Latency."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.automation.engine import AutomationEngine
from backend.config import PROJECT_ROOT, Settings
from backend.database.db import Database
from backend.main import create_app
from backend.services.sensor_validator import validate_sensor_payload
from voice_assistant.command_parser import parse_command
from voice_assistant.emergency_manager import EmergencyManager
from voice_assistant.intent_engine import priority_of_intent
from voice_assistant.notification_service import TelegramNotificationService
from voice_assistant.wake_word import OpenWakeWordDetector


def _test_settings(tmp_path: Path, **overrides) -> Settings:
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    defaults = dict(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "jarvis_p17.db"),
        SMARTROOM_SECRET_KEY="test-secret-phase17-key",
        SMARTROOM_ENV_FILE=str(env_file),
        OLLAMA_BASE_URL="http://127.0.0.1:19999",
        TELEGRAM_BOT_TOKEN="123456789:ABCDEFGH_TEST_TOKEN_SECRET_VALUE",
        TELEGRAM_CHAT_ID="987654321",
        TELEGRAM_ENABLED=True,
        EMERGENCY_ALERTS_ENABLED=True,
        REPORT_TIMEZONE="Asia/Kolkata",
    )
    defaults.update(overrides)
    return Settings(**defaults)


def test_openwakeword_model_loads_and_scores_silence():
    det = OpenWakeWordDetector(threshold=0.5)
    assert det.ensure_loaded() is True
    score = det.score_frame(np.zeros(1280, dtype=np.int16))
    assert 0.0 <= score < 0.5
    assert det.detect_frame(np.zeros(1280, dtype=np.int16)) is False


def test_hassil_negation_safety_and_priority_routing():
    assert parse_command("Do not turn on the fan").intent == "negated_blocked"
    assert parse_command("Never turn on the light").intent == "negated_blocked"
    assert parse_command("Don't activate the buzzer").intent == "negated_blocked"

    ack = parse_command("Acknowledge the emergency")
    assert ack.intent == "emergency_ack"
    assert priority_of_intent(ack.intent) == 1

    oled_cmd = parse_command("Next OLED page")
    assert oled_cmd.intent == "oled_next"
    assert priority_of_intent(oled_cmd.intent) == 2

    mq2_cmd = parse_command("Check MQ2 smoke sensor")
    assert mq2_cmd.intent == "query_mq2"
    assert priority_of_intent(mq2_cmd.intent) == 3

    bat_cmd = parse_command("What is my laptop battery level?")
    assert bat_cmd.intent == "laptop_battery"
    assert priority_of_intent(bat_cmd.intent) == 4


def test_local_command_latency_below_500ms_even_when_ollama_down(tmp_path):
    app = create_app(_test_settings(tmp_path))
    with TestClient(app) as client:
        prompts = [
            "Hey Jarvis, turn on the light",
            "What is the room temperature?",
            "What is my RAM usage?",
            "Remember my preferred temperature is 26 degrees",
            "What do you remember about me?",
        ]
        for p in prompts:
            t0 = time.perf_counter()
            res = client.post("/api/voice/command", json={"text": p})
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            assert res.status_code == 200
            body = res.json()
            assert body["provider"] == "deterministic_local"
            assert elapsed_ms < 500.0


def test_hardware_independence_reports_offline_honestly_without_sim_fallback(tmp_path):
    app = create_app(_test_settings(tmp_path, SMARTROOM_MODE="hardware", HARDWARE_TRANSPORT="http", ESP32_BASE_URL="http://127.0.0.1:19998"))
    with TestClient(app) as client:
        st = client.get("/api/state").json()
        assert st["mode"] == "hardware"
        assert st["is_simulated"] is False
        assert st["esp32_connected"] is False
        assert st["temperature_c"] is None
        assert st["led_color"] == "OFFLINE"  # Separate OFFLINE state, never falsely GREEN or YELLOW motion

        res = client.post("/api/voice/command", json={"text": "Is ESP32 connected?"})
        assert res.status_code == 200
        assert "OFFLINE" in res.json()["reply"]

        res_time = client.post("/api/voice/command", json={"text": "What is my CPU usage?"})
        assert res_time.status_code == 200
        assert "CPU" in res_time.json()["reply"]


def test_tri_led_and_mq2_combustible_gas_relay_safety():
    rules = {"gas_threshold_pct": 45.0, "temp_threshold_c": 30.0, "temp_hysteresis_c": 2.0, "light_timeout_seconds": 30}
    eng = AutomationEngine()

    # Normal verified telemetry -> GREEN
    assert eng.evaluate_led_mode(
        {"is_simulated": False, "esp32_connected": True, "temperature_c": 27.0, "gas_relative_pct": 12.0, "sensor_health": {"dht": {"ok": True}}},
        rules,
    ) == "GREEN"

    # Sensor fault -> YELLOW (never GREEN)
    assert eng.evaluate_led_mode(
        {"is_simulated": False, "esp32_connected": True, "temperature_c": None, "sensor_health": {"dht": {"ok": False}}},
        rules,
    ) == "YELLOW"

    # Suspected combustible MQ-2 gas -> RED + relay forced FALSE (anti-spark protection!) even at 33C
    dec = eng.evaluate(
        {"temperature_c": 33.0, "gas_relative_pct": 15.0, "mq2_relative_pct": 62.0, "sensor_health": {}},
        rules,
        now_ts=100.0,
    )
    assert dec["fan_on"] is False
    assert dec["buzzer_on"] is True
    assert eng.evaluate_led_mode(
        {"is_simulated": False, "esp32_connected": True, "temperature_c": 33.0, "mq2_relative_pct": 62.0, "sensor_health": {}},
        rules,
    ) == "RED"

    # Uncalibrated sensor validation still never creates fake ppm/AQI
    clean = validate_sensor_payload({"temperature_c": 28.0, "humidity_pct": 55.0, "gas_raw": 800, "mq2_raw": 1900})
    assert clean["mq2_raw"] == 1900
    assert clean["co2_ppm"] is None


def test_aligned_5min_ist_telegram_scheduler_and_anti_duplicate_and_queue(tmp_path, monkeypatch):
    sent_messages: list[str] = []
    fail_network = {"down": False}

    def fake_post(self, url, json=None, **kwargs):
        if fail_network["down"]:
            raise httpx.ConnectError("Simulated internet outage")
        sent_messages.append(json["text"])
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(sent_messages)}})

    monkeypatch.setattr(httpx.Client, "post", fake_post)

    settings = _test_settings(tmp_path)
    app = create_app(settings)
    with TestClient(app) as client:
        # Access controller via health/state dependency setup or direct Database check:
        from backend.services.room_controller import RoomController

        db = Database(settings.resolved_db_path)
        ctrl = RoomController(settings, db)

        # 10:00 AM IST == 04:30 AM UTC
        t1000 = datetime(2026, 12, 30, 4, 30, 0, tzinfo=timezone.utc)
        r1 = ctrl.run_scheduled_report_tick(now_utc=t1000)
        assert r1["sent"] is True
        assert len(sent_messages) == 1
        assert "JARVIS AI — ROOM REPORT" in sent_messages[0]
        assert settings.telegram_bot_token not in sent_messages[0]

        # Same 5-min window (10:03 AM IST) MUST NOT send a duplicate
        t1003 = datetime(2026, 12, 30, 4, 33, 0, tzinfo=timezone.utc)
        r2 = ctrl.run_scheduled_report_tick(now_utc=t1003)
        assert r2["sent"] is False
        assert r2["reason"] == "already_sent_in_bucket"
        assert len(sent_messages) == 1

        # Simulate restart of RoomController reading persisted notification_state -> still blocked in 10:04 bucket
        ctrl_restarted = RoomController(settings, db)
        r2b = ctrl_restarted.run_scheduled_report_tick(now_utc=datetime(2026, 12, 30, 4, 34, 0, tzinfo=timezone.utc))
        assert r2b["sent"] is False

        # Internet goes down at 10:05 AM IST -> report queued
        fail_network["down"] = True
        t1005 = datetime(2026, 12, 30, 4, 35, 0, tzinfo=timezone.utc)
        r3 = ctrl.run_scheduled_report_tick(now_utc=t1005)
        assert r3["sent"] is False
        assert r3["queued"] is True

        # Internet restores at 10:10 AM IST -> offline queue flushes 1 recovery summary + current report
        fail_network["down"] = False
        t1010 = datetime(2026, 12, 30, 4, 40, 0, tzinfo=timezone.utc)
        r4 = ctrl.run_scheduled_report_tick(now_utc=t1010)
        assert r4["sent"] is True
        assert any("Offline Queue Summary" in m for m in sent_messages)
        # Ensure masked status endpoint never leaks raw Telegram token
        tg_status = client.get("/api/telegram/status").json()
        assert settings.telegram_bot_token not in str(tg_status)


def test_emergency_immediate_60s_cooldown_and_recovery(tmp_path, monkeypatch):
    sent_alerts: list[str] = []

    def fake_post(self, url, json=None, **kwargs):
        sent_alerts.append(json["text"])
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(sent_alerts)}})

    monkeypatch.setattr(httpx.Client, "post", fake_post)

    now_val = [100.0]
    settings = _test_settings(tmp_path, CRITICAL_TEMP_C=38.0, EMERGENCY_REPEAT_SECONDS=60)
    db = Database(settings.resolved_db_path)
    notifier = TelegramNotificationService(settings, db)
    em = EmergencyManager(settings, db, notifier, clock=lambda: now_val[0])
    rules = {"gas_threshold_pct": 45.0}

    # Immediate trigger at t=100
    snap1 = em.evaluate_state({"temperature_c": 41.2, "gas_raw": 600, "gas_relative_pct": 14.0}, rules)
    assert snap1["emergency_active"] is True
    assert len(sent_alerts) == 1
    assert "JARVIS AI EMERGENCY" in sent_alerts[0]

    # At t=120 (only 20s later) -> no spam repeat
    now_val[0] = 120.0
    em.evaluate_state({"temperature_c": 41.5, "gas_raw": 600, "gas_relative_pct": 14.0}, rules)
    assert len(sent_alerts) == 1

    # At t=165 (>60s cooldown) -> 1 reminder sent
    now_val[0] = 165.0
    em.evaluate_state({"temperature_c": 41.5, "gas_raw": 600, "gas_relative_pct": 14.0}, rules)
    assert len(sent_alerts) == 2
    assert "REMINDER" in sent_alerts[1]

    # At t=175 temperature normalizes -> single recovery ✅ message
    now_val[0] = 175.0
    snap2 = em.evaluate_state({"temperature_c": 29.0, "gas_raw": 600, "gas_relative_pct": 14.0}, rules)
    assert snap2["emergency_active"] is False
    assert len(sent_alerts) == 3
    assert "CONDITION RECOVERED" in sent_alerts[2]


def test_memory_crud_and_secret_protection(tmp_path):
    app = create_app(_test_settings(tmp_path))
    with TestClient(app) as client:
        r1 = client.post("/api/voice/command", json={"text": "Remember my favorite room mode is quiet night"})
        assert r1.status_code == 200
        assert "quiet night" in r1.json()["reply"]

        r2 = client.post("/api/voice/command", json={"text": "What do you remember about me?"})
        assert "quiet night" in r2.json()["reply"]

        r3 = client.post("/api/voice/command", json={"text": "Forget my favorite room mode"})
        assert "Forgotten" in r3.json()["reply"]

        r4 = client.post("/api/voice/command", json={"text": "Remember my password is secret123"})
        assert "cannot store credentials" in r4.json()["reply"].lower()


def test_simplified_ui_integrity_no_diagnostics_no_settings():
    html = (PROJECT_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'data-section="diagnostics"' not in html
    assert 'data-section="settings"' not in html
    assert "tg-last-report" in html
    assert "voice-emergency-pill" in html
