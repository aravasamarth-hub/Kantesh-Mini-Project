"""Phase 20 Automated Verification: 100+ Command Variations, Compound Commands, PTB Integration & P50/P95 Latency."""

from __future__ import annotations

import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from backend.config import PROJECT_ROOT, Settings
from backend.database.db import Database
from backend.main import create_app
from voice_assistant.command_parser import parse_command, parse_compound_commands
from voice_assistant.emergency_manager import EmergencyManager
from voice_assistant.notification_service import TelegramNotificationService


def _settings(tmp_path: Path, **overrides) -> Settings:
    envf = tmp_path / ".env"
    envf.write_text("", encoding="utf-8")
    cfg = dict(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "phase20.db"),
        SMARTROOM_SECRET_KEY="phase20-secret",
        SMARTROOM_ENV_FILE=str(envf),
        OLLAMA_BASE_URL="http://127.0.0.1:19999",
        TELEGRAM_BOT_TOKEN="123456789:TEST_PTB_TOKEN_ABC_XYZ_0123456",
        TELEGRAM_CHAT_ID="555444333",
        TELEGRAM_ENABLED=True,
        EMERGENCY_ALERTS_ENABLED=True,
        REPORT_TIMEZONE="Asia/Kolkata",
    )
    cfg.update(overrides)
    return Settings(**cfg)


COMMAND_MATRIX: list[tuple[str, str]] = [
    # Wake & Session (8)
    ("Hey Jarvis", "wake_activate"),
    ("Jarvis", "wake_activate"),
    ("Hello Jarvis", "wake_activate"),
    ("Activate Jarvis", "wake_activate"),
    ("Stay active", "session_extend"),
    ("Extend session", "session_extend"),
    ("Go to sleep", "session_sleep"),
    ("Enter standby mode", "session_sleep"),
    # Negation Guard (6)
    ("Do not turn on the fan", "negated_blocked"),
    ("Don't turn on the light", "negated_blocked"),
    ("Never activate the buzzer", "negated_blocked"),
    ("Avoid switching on the LED", "negated_blocked"),
    ("Please don't turn on the fan", "negated_blocked"),
    ("Do not turn on OLED display", "negated_blocked"),
    # Fan Controls (10)
    ("Turn on the fan", "fan_on"),
    ("Switch on the fan", "fan_on"),
    ("Start the fan", "fan_on"),
    ("Fan on", "fan_on"),
    ("पंखा चालू करो", "fan_on"),
    ("Turn off the fan", "fan_off"),
    ("Stop the fan", "fan_off"),
    ("Fan off", "fan_off"),
    ("Enable automatic fan", "fan_auto_enable"),
    ("Disable automatic fan", "fan_auto_disable"),
    # Light & Combined (12)
    ("Turn on the light", "light_on"),
    ("Switch on the light", "light_on"),
    ("Light on", "light_on"),
    ("Turn off the light", "light_off"),
    ("Switch off the light", "light_off"),
    ("Light off", "light_off"),
    ("Turn on both light and fan", "both_on"),
    ("Turn off both light and fan", "both_off"),
    ("Turn everything off", "all_off"),
    ("Enable automatic lighting", "auto_enable"),
    ("Disable automatic lighting", "auto_disable"),
    ("Automatic room mode", "auto_enable"),
    # Buzzer & Emergency (8)
    ("Turn on the buzzer", "buzzer_on"),
    ("Turn off the buzzer", "buzzer_off"),
    ("Silence the alarm", "buzzer_silence"),
    ("Test the buzzer", "buzzer_test"),
    ("Acknowledge the emergency", "emergency_ack"),
    ("Clear emergency", "emergency_ack"),
    ("Stop speaking", "stop_speaking"),
    ("Cancel that", "cancel_request"),
    # OLED & Tri-LED Controls (12)
    ("Turn off OLED display", "oled_off"),
    ("Turn on OLED display", "oled_on"),
    ("Next OLED page", "oled_next"),
    ("Show environment on OLED", "oled_page_0"),
    ("Show motion on OLED", "oled_page_1"),
    ("Show air on OLED", "oled_page_2"),
    ("Set green LED", "led_green"),
    ("Set yellow LED", "led_yellow"),
    ("Set red LED", "led_red"),
    ("Test green LED", "test_led_green"),
    ("Test yellow LED", "test_led_yellow"),
    ("Test red LED", "test_led_red"),
    # Sensors & Diagnostics (18)
    ("What is the room temperature?", "query_temperature"),
    ("Check temperature", "query_temperature"),
    ("कमरे का तापमान क्या है", "query_temperature"),
    ("What is the humidity?", "query_humidity"),
    ("Check humidity", "query_humidity"),
    ("Check air quality", "query_air_quality"),
    ("Check MQ-135 sensor", "query_mq135"),
    ("What is the MQ2 reading?", "query_mq2"),
    ("Check smoke sensor", "query_mq2"),
    ("Is anyone in the room?", "query_motion"),
    ("Was motion detected?", "query_motion"),
    ("ಯಾರಾದರೂ ರೂಮಿನಲ್ಲಿ ಇದ್ದಾರಾ?", "query_motion"),
    ("When was last motion detected?", "query_last_motion"),
    ("Is ESP32 connected?", "query_esp32_status"),
    ("Check Arduino UNO status", "query_arduino_status"),
    ("Give me a complete room status", "query_status"),
    ("Is the fan running?", "query_fan_status"),
    ("Is the light on?", "query_light_status"),
    # Telegram, Reports, Alerts, History (10)
    ("Send room report to my phone", "send_report_phone"),
    ("Send today's summary", "telegram_today_summary"),
    ("Pause routine notifications", "telegram_pause_routine"),
    ("Resume notifications", "telegram_resume_routine"),
    ("Show active alerts", "show_alerts"),
    ("Show sensor history", "show_history"),
    ("Export today's report", "export_report"),
    ("Open the dashboard", "open_dashboard"),
    ("Repeat that", "repeat_last"),
    ("Explain briefly", "explain_brief"),
    # Laptop Tools & Memory (20)
    ("What is my battery level?", "laptop_battery"),
    ("Check CPU usage", "laptop_cpu"),
    ("What is my RAM usage?", "laptop_ram"),
    ("Check available storage", "laptop_storage"),
    ("Check Wi-Fi connection status", "laptop_wifi"),
    ("Check internet connection", "laptop_internet"),
    ("What time is it?", "tell_time_date"),
    ("Open Chrome", "laptop_open_chrome"),
    ("Open Microsoft Edge", "laptop_open_edge"),
    ("Open Calculator", "laptop_open_calculator"),
    ("Open Notepad", "laptop_open_notepad"),
    ("Open File Explorer", "laptop_open_explorer"),
    ("Open Arduino IDE", "laptop_open_arduino"),
    ("Increase volume", "laptop_volume_up"),
    ("Decrease volume", "laptop_volume_down"),
    ("Mute audio", "laptop_mute_toggle"),
    ("Remember my preferred temperature is 26 degrees", "memory_remember"),
    ("What do you remember about me?", "memory_recall"),
    ("Forget my preferred temperature", "memory_forget"),
    ("Clear my conversation history", "memory_clear"),
]


def test_over_100_command_variations_and_latency(tmp_path):
    assert len(COMMAND_MATRIX) >= 100
    for text, expected in COMMAND_MATRIX:
        parsed = parse_command(text)
        assert parsed.intent == expected, f"Expected {expected!r} for {text!r}, got {parsed.intent!r}"

    # Verify API P50 and P95 latency on deterministic subset
    app = create_app(_settings(tmp_path))
    latencies: list[float] = []
    with TestClient(app) as client:
        for text, _ in COMMAND_MATRIX[:30]:
            t0 = time.perf_counter()
            res = client.post("/api/voice/command", json={"text": text})
            dt = (time.perf_counter() - t0) * 1000.0
            assert res.status_code == 200
            latencies.append(dt)
    latencies.sort()
    p50 = statistics.median(latencies)
    p95 = latencies[max(0, int(len(latencies) * 0.95) - 1)]
    assert p50 < 500.0
    assert p95 < 500.0


def test_compound_multi_command_execution_and_pause_routine(tmp_path, monkeypatch):
    sent_texts: list[str] = []
    orig_post = httpx.Client.post

    def fake_post(self, url, **kwargs):
        if "api.telegram.org" in str(url):
            payload = kwargs.get("json") or {}
            sent_texts.append(payload.get("text", ""))
            return httpx.Response(200, json={"ok": True, "result": {"message_id": len(sent_texts)}})
        return orig_post(self, url, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", fake_post)

    # Compound parsing splits cleanly while respecting negation
    clauses = parse_compound_commands("JARVIS, turn on the light and tell me the room temperature")
    assert [c.intent for c in clauses] == ["light_on", "query_temperature"]

    safe_mix = parse_compound_commands("Turn on the light and do not turn on the fan")
    assert [c.intent for c in safe_mix] == ["light_on", "negated_blocked"]

    app = create_app(_settings(tmp_path))
    with TestClient(app) as client:
        r = client.post("/api/voice/command", json={"text": "JARVIS, turn on the light and tell me the room temperature"})
        assert r.status_code == 200
        data = r.json()
        assert data["state"]["light_on"] is True
        assert "degrees Celsius" in data["reply"]

        # Verify pause routine notifications stops routine reports ONLY, NOT emergency alerts
        r_pause = client.post("/api/voice/command", json={"text": "Pause routine notifications"})
        assert r_pause.status_code == 200
        assert "Emergency safety warnings remain active" in r_pause.json()["reply"]

        r_state = client.get("/api/telegram/status").json()
        assert r_state["routine_paused"] is True
        assert r_state["job_queue_available"] is True

        # Check EmergencyManager still fires when routine reports are paused
        s = _settings(tmp_path)
        db = Database(s.resolved_db_path)
        tg = TelegramNotificationService(s, db)
        tg.set_routine_paused(True)
        em = EmergencyManager(s, db, tg)
        em.evaluate_state({"temperature_c": 42.0, "gas_raw": 500, "gas_relative_pct": 12.0}, {"gas_threshold_pct": 45.0})
        assert any("JARVIS AI EMERGENCY" in txt for txt in sent_texts)

        # Verify 5th LED control card is present in UI HTML
        html = (PROJECT_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        assert "card-led-indicators" in html
        assert "NODE_01" in html
