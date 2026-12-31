"""Phase 11 Final Verification Tests: JARVIS branding, 600s simulated session, timed controls, combined commands & hardware safety."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.database.db import Database
from backend.main import create_app
from backend.services.room_controller import RoomController
from backend.services.serial_bridge import SerialBridge
from voice_assistant.command_parser import parse_command
from voice_assistant.session_manager import JarvisSessionManager
from voice_assistant.tray_app import NovaTrayService


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += seconds
        return self.now


def test_jarvis_wake_phrases_and_full_600_second_simulated_timeout():
    clock = FakeClock(1000.0)
    mgr = JarvisSessionManager(duration_seconds=600.0, clock=clock)

    assert mgr.snapshot()["status"] == "standby"

    for phrase in ("Hey Jarvis", "Jarvis", "Hello Jarvis", "Activate Jarvis"):
        p = parse_command(phrase)
        assert p.wake_word_detected is True
        assert p.intent == "wake_activate"

    # Activate -> active for full 600s
    s1 = mgr.activate()
    assert s1["active"] is True
    assert s1["remaining_s"] == 600

    # At 599s, still active
    clock.advance(599.0)
    assert mgr.is_active() is True
    assert mgr.snapshot()["remaining_s"] == 1

    # "Stay active" extends back to 600s
    assert parse_command("Stay active").intent == "session_extend"
    s2 = mgr.extend()
    assert s2["remaining_s"] == 600

    # Advance full 600s -> enters standby with exact announcement
    clock.advance(600.0)
    notice = mgr.check_timeout()
    assert notice == "Sir, I am entering standby mode."
    assert mgr.is_active() is False
    assert mgr.snapshot()["status"] == "standby"

    # Manual sleep also returns exact announcement
    mgr.activate()
    assert parse_command("Go to sleep").intent == "session_sleep"
    assert mgr.enter_standby()["status"] == "standby"


def test_timed_light_and_fan_commands_with_simulated_clock(tmp_path: Path):
    clock = FakeClock(500.0)
    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "timed.db"),
    )
    db = Database(settings.resolved_db_path)
    ctrl = RoomController(settings, db, clock=clock)

    async def run():
        # "Turn on the light for five minutes"
        p_light = parse_command("Turn on the light for five minutes")
        assert p_light.intent == "light_on"
        assert p_light.duration_seconds == 300
        assert p_light.delayed is False

        await ctrl.set_device("light", True, actor="voice")
        ctrl.schedule_device_timer("light", 300, False, actor="voice")
        assert ctrl.state["light_on"] is True
        assert ctrl.state["light_auto"] is False

        clock.advance(299.0)
        await ctrl.tick_timers()
        assert ctrl.state["light_on"] is True  # Still ON at 299s

        clock.advance(1.0)
        await ctrl.tick_timers()
        assert ctrl.state["light_on"] is False  # Turned OFF at 300s

        # "Turn off the fan after ten minutes"
        p_fan_delay = parse_command("Turn off the fan after ten minutes")
        assert p_fan_delay.intent == "fan_off"
        assert p_fan_delay.duration_seconds == 600
        assert p_fan_delay.delayed is True

        await ctrl.set_device("fan", True, actor="voice")
        ctrl.schedule_device_timer("fan", 600, False, actor="voice")
        clock.advance(599.0)
        await ctrl.tick_timers()
        assert ctrl.state["fan_on"] is True  # Still ON at 599s

        clock.advance(1.0)
        await ctrl.tick_timers()
        assert ctrl.state["fan_on"] is False  # Turned OFF at 600s

    asyncio.run(run())


def test_combined_commands_status_queries_and_hardware_safety_lock(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="hardware",
        HARDWARE_TRANSPORT="serial",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "jarvis_hw.db"),
        ALLOW_RELAY_ACTIVATION=False,
    )
    app = create_app(settings)
    ctrl = app.state.controller
    bridge: SerialBridge = ctrl.serial_bridge

    fake_esp = MagicMock()
    fake_esp.is_open = True
    fake_esp.in_waiting = 0
    fake_uno = MagicMock()
    fake_uno.is_open = True
    fake_uno.in_waiting = 0
    bridge._esp_ser = fake_esp
    bridge.esp32_connected = True
    bridge.esp32_port = "COM4"
    bridge.esp32_last_rx_ts = 1e12
    bridge.latest_esp32 = {"dht_ok": True, "temp_c": 29.5, "hum_pct": 44.0, "mq_raw": 120, "mq_mv": 240, "pir": 0, "pir_ready": True, "led_on": False}
    bridge._uno_ser = fake_uno
    bridge.uno_connected = True
    bridge.uno_port = "COM3"
    bridge._try_connect_ports = lambda now: None

    with TestClient(app) as client:
        # JARVIS branding check
        assert "JARVIS AI" in client.get("/api/health").json()["app"]
        assert "JARVIS AI" in client.get("/").text
        assert "JARVIS AI" in client.get("/manifest.webmanifest").text

        # Wake activation via API voice command
        r_wake = client.post("/api/voice/command", json={"text": "Activate Jarvis"}).json()
        assert r_wake["reply"] == "Yes Sir, I am listening."
        assert r_wake["session"]["active"] is True
        assert r_wake["session"]["remaining_s"] == 600

        # Combined ON while safety lock active -> light turns ON cleanly, fan remains LOCKED OFF
        r_both = client.post("/api/voice/command", json={"text": "Turn on both light and fan"}).json()
        assert r_both["intent"] == "both_on"
        assert r_both["state"]["light_on"] is True
        assert r_both["state"]["fan_on"] is False
        assert "safety lock" in r_both["reply"].lower()

        # Fan status honestly reports lock + no D2 verification
        r_fan_q = client.post("/api/voice/command", json={"text": "Is the fan running?"}).json()
        assert r_fan_q["intent"] == "query_fan_status"
        assert "safety lock" in r_fan_q["reply"].lower()

        r_light_q = client.post("/api/voice/command", json={"text": "Is the light on?"}).json()
        assert r_light_q["intent"] == "query_light_status"
        assert "on" in r_light_q["reply"].lower()

        # Timed light command via API + auto room restore
        r_timed = client.post("/api/voice/command", json={"text": "Turn on the light for five minutes"}).json()
        assert r_timed["state"]["light_timer_rem_s"] == 300
        assert "5 minutes" in r_timed["reply"]

        r_auto = client.post("/api/voice/command", json={"text": "Enable automatic room mode"}).json()
        assert r_auto["intent"] == "auto_enable"
        assert r_auto["state"]["light_auto"] is True
        assert r_auto["state"]["fan_auto"] is True

        # Air quality stays honest uncalibrated
        r_air = client.post("/api/voice/command", json={"text": "How is the air quality?"}).json()
        assert "uncalibrated" in r_air["reply"].lower()

        # Sleep command puts session back to standby
        r_sleep = client.post("/api/voice/command", json={"text": "Go to sleep"}).json()
        assert r_sleep["reply"] == "Sir, I am entering standby mode."
        assert r_sleep["session"]["status"] == "standby"


def test_tray_continuous_wake_enabled_by_default():
    svc = NovaTrayService()
    assert svc.settings.nova_wake_word_enabled is True
    assert svc.continuous_enabled is True


def test_serial_bridge_reconnect_resets_stale_rx_timestamp(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="hardware",
        HARDWARE_TRANSPORT="serial",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "sb_reconn.db"),
    )
    bridge = SerialBridge(settings, lock_dir=tmp_path)
    fake_esp = MagicMock()
    fake_esp.is_open = True
    fake_esp.in_waiting = 0
    bridge._esp_ser = fake_esp
    bridge.esp32_connected = True
    bridge.esp32_last_rx_ts = 100.0
    bridge._esp_connect_ts = 98.0

    # Stale >12s closes ESP32 cleanly AND clears esp32_last_rx_ts so reconnect never loops
    bridge._read_esp32_lines(115.0)
    assert bridge.esp32_connected is False
    assert bridge.esp32_last_rx_ts is None
    assert bridge._esp_connect_ts is None

    # Simulated reopen immediately after disconnect stays connected during fresh grace window
    bridge._esp_ser = fake_esp
    bridge.esp32_connected = True
    bridge._esp_connect_ts = 116.0
    bridge._read_esp32_lines(117.0)
    assert bridge.esp32_connected is True
