"""Phase 24 Validation Tests: Ack Persistence, Multi-Location Isolation, >50 Queue Drain, LED OFFLINE & Process Safety."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import httpx

from backend.automation.engine import AutomationEngine
from backend.config import PROJECT_ROOT, Settings
from backend.database.db import Database
from backend.main import create_app
from backend.services.multi_location import MultiLocationManager
from fastapi.testclient import TestClient
from scripts.jarvis_proc import _is_project_process, inspect_system_state
from voice_assistant.command_parser import parse_command
from voice_assistant.emergency_manager import EmergencyManager
from voice_assistant.notification_service import TelegramNotificationService


def _settings(tmp_path: Path, **overrides) -> Settings:
    envf = tmp_path / ".env"
    envf.write_text("", encoding="utf-8")
    cfg = dict(
        SMARTROOM_MODE="hardware",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "phase24.db"),
        SMARTROOM_SECRET_KEY="phase24-secret",
        SMARTROOM_ENV_FILE=str(envf),
        OLLAMA_BASE_URL="http://127.0.0.1:19999",
        TELEGRAM_BOT_TOKEN="111222333:TEST_P24_TOKEN_SECRET_VALUE_999",
        TELEGRAM_CHAT_ID="444555666",
        TELEGRAM_ENABLED=True,
        EMERGENCY_ALERTS_ENABLED=True,
        CRITICAL_TEMP_C=38.0,
        MQ2_ALERT_PCT=45.0,
        REPORT_TIMEZONE="Asia/Kolkata",
    )
    cfg.update(overrides)
    return Settings(**cfg)


def test_emergency_acknowledgement_persists_across_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(
        httpx.Client,
        "post",
        lambda self, url, **kw: httpx.Response(200, json={"ok": True, "result": {"message_id": 1}}),
    )
    s = _settings(tmp_path)
    db = Database(s.resolved_db_path)
    tg = TelegramNotificationService(s, db)
    em1 = EmergencyManager(s, db, tg)
    em1.evaluate_state({"temperature_c": 41.0, "esp32_connected": True}, {"gas_threshold_pct": 45.0})
    snap_ack = em1.acknowledge()
    assert snap_ack["emergency_acknowledged"] is True

    # Simulate process restart -> both active and acknowledged MUST persist!
    em2 = EmergencyManager(s, db, tg)
    assert em2.active is True
    assert em2.acknowledged is True


def test_multi_location_isolation_and_three_simulated_nodes(tmp_path):
    s = _settings(tmp_path)
    app = create_app(s)
    with TestClient(app) as client:
        res = client.post("/api/locations/demo-sim")
        assert res.status_code == 200
        body = res.json()
        assert body["seeded"] == 3
        assert body["is_simulated"] is True

        locs = client.get("/api/locations").json()["items"]
        ids = {n["node_id"]: n for n in locs}
        assert {"SIM_NODE_01", "SIM_NODE_02", "SIM_NODE_03"}.issubset(ids.keys())

        # Independent emergency & node_type separation
        assert ids["SIM_NODE_01"]["node_type"] == "simulated"
        assert ids["SIM_NODE_01"]["emergency_active"] is False
        assert ids["SIM_NODE_03"]["emergency_active"] is True

        # Database history never mixes readings between locations
        h1 = client.get("/api/locations/SIM_NODE_01/history").json()["items"]
        h3 = client.get("/api/locations/SIM_NODE_03/history").json()["items"]
        assert len(h1) == 1 and h1[0]["location_id"] == "SIM_NODE_01"
        assert len(h3) == 1 and h3[0]["location_id"] == "SIM_NODE_03"

        # History and CSV export filtered by simulated node work even while dashboard is in hardware mode
        hist_n3 = client.get("/api/history?location_id=SIM_NODE_03").json()["items"]
        assert len(hist_n3) == 1 and hist_n3[0]["location_id"] == "SIM_NODE_03"
        csv_n3 = client.get("/api/history/export.csv?location_id=SIM_NODE_03").text
        assert "SIM_NODE_03" in csv_n3 and "SIM_NODE_01" not in csv_n3


def test_telegram_large_queue_over_50_concurrency_and_429_rate_limit(tmp_path, monkeypatch):
    s = _settings(tmp_path)
    db = Database(s.resolved_db_path)
    tg = TelegramNotificationService(s, db)

    # Enqueue 65 messages: 60 routine reports + 5 chronological emergencies
    for idx in range(60):
        db.enqueue_notification("report", "info", {"text": f"report-{idx}"})
    for idx in range(5):
        db.enqueue_notification("emergency", "critical", {"text": f"emerg-{idx}"})

    delivered: list[str] = []
    orig_post = httpx.Client.post

    def fake_post(self, url, **kwargs):
        if "api.telegram.org" in str(url):
            delivered.append((kwargs.get("json") or {}).get("text", ""))
            return httpx.Response(200, json={"ok": True, "result": {"message_id": len(delivered)}})
        return orig_post(self, url, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    res = tg.flush_queue_sync()
    assert res["remaining"] == 0
    assert res["flushed"] == 65
    # Exact delivery: 5 emergencies chronologically first + 1 single consolidated summary!
    assert len(delivered) == 6
    for i in range(5):
        assert f"emerg-{i}" in delivered[i]
    assert "60 missed reports" in delivered[5]

    # HTTP 429 rate-limit response cleanly captured without leaking bot token
    def fake_429(self, url, **kwargs):
        return httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 12}})

    monkeypatch.setattr(httpx.Client, "post", fake_429)
    r429 = tg.send_message_sync("rate test", category="test", queue_on_failure=False)
    assert r429["ok"] is False
    assert "retry_after=12s" in str(r429["reason"])
    assert s.telegram_bot_token not in str(r429["reason"])


def test_led_offline_state_distinct_from_motion_and_17_voice_commands():
    eng = AutomationEngine()
    rules = {"gas_threshold_pct": 45.0}
    assert eng.evaluate_led_mode({"is_simulated": False, "esp32_connected": False}, rules) == "OFFLINE"
    assert eng.evaluate_led_mode({"is_simulated": False, "esp32_connected": True, "motion_detected": True}, rules) == "YELLOW"
    assert eng.evaluate_led_mode({"is_simulated": False, "esp32_connected": True, "temperature_c": 26.0, "sensor_health": {"dht": {"ok": True}}}, rules) == "GREEN"
    assert eng.evaluate_led_mode({"is_simulated": False, "esp32_connected": True, "emergency_active": True, "motion_detected": True}, rules) == "RED"

    required_17 = [
        ("Hey Jarvis.", "wake_activate"),
        ("What is the time?", "tell_time_date"),
        ("Check laptop battery.", "laptop_battery"),
        ("Check my RAM usage.", "laptop_ram"),
        ("Open Calculator.", "laptop_open_calculator"),
        ("Open Notepad.", "laptop_open_notepad"),
        ("Open my dashboard.", "open_dashboard"),
        ("What is the room temperature?", "query_temperature"),
        ("Check ESP32 connection.", "query_esp32_status"),
        ("Check Arduino connection.", "query_arduino_status"),
        ("Check air quality.", "query_air_quality"),
        ("Show active alerts.", "show_alerts"),
        ("Give me a complete room report.", "query_status"),
        ("Send the report to my phone.", "send_report_phone"),
        ("Set a timer for one minute.", "laptop_set_timer"),
        ("Stop speaking.", "stop_speaking"),
        ("Go to sleep.", "session_sleep"),
    ]
    for phrase, expected in required_17:
        assert parse_command(phrase).intent == expected


def test_jarvis_proc_detects_occupied_http_errors(monkeypatch):
    def fake_get(url, timeout=1.5):
        return httpx.Response(404, text="Not Found")

    monkeypatch.setattr(httpx, "get", fake_get)
    snap = inspect_system_state(port=59999)
    assert snap["health_status"] == "port_http_404"


def test_ai_engine_skips_canned_offline_turns_from_context():
    from voice_assistant.ai_engine import AIEngine

    msgs = AIEngine._build_chat_messages(  # noqa: SLF001
        "What is a DHT22 sensor?",
        "System prompt",
        recent_turns=[
            {"transcript": "hi", "reply": "I'm offline for general chat right now, Sir. Ask me about room temperature..."},
            {"transcript": "who are you?", "reply": "I am JARVIS AI, Sir."},
        ],
    )
    roles_content = [(m["role"], m["content"]) for m in msgs]
    assert not any("offline for general chat" in c for _, c in roles_content)
    assert any("I am JARVIS AI, Sir." in c for _, c in roles_content)
