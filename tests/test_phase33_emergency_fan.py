"""Phase 33 tests: Emergency-only and Red-light-blinking-only fan automation."""

from pathlib import Path
from unittest.mock import MagicMock
import asyncio
import time

from backend.automation.engine import AutomationEngine
from backend.config import Settings
from backend.database.db import DEFAULT_RULES, Database
from backend.services.room_controller import RoomController
from backend.services.serial_bridge import evaluate_relay_hysteresis


def test_emergency_only_relay_hysteresis_stays_off_for_normal_high_temp() -> None:
    # 31.8C with NO emergency and Green/Yellow LED -> Fan MUST stay OFF
    on_norm, r_norm = evaluate_relay_hysteresis(
        temp_c=31.8,
        dht_ok=True,
        telemetry_age_s=1.0,
        prev_commanded_on=False,
        emergency_only=True,
    )
    assert on_norm is False
    assert r_norm == "NORMAL_NO_EMERGENCY_OFF"

    # Emergency active OR blinking Red LED -> Fan MUST turn ON
    on_em, r_em = evaluate_relay_hysteresis(
        temp_c=27.0,
        dht_ok=True,
        telemetry_age_s=1.0,
        prev_commanded_on=False,
        emergency_active=True,
        emergency_only=True,
    )
    assert on_em is True
    assert r_em == "EMERGENCY_FAN_ON"

    on_red, r_red = evaluate_relay_hysteresis(
        temp_c=27.0,
        dht_ok=True,
        telemetry_age_s=1.0,
        prev_commanded_on=False,
        red_blinking=True,
        emergency_only=True,
    )
    assert on_red is True
    assert r_red == "EMERGENCY_FAN_ON"

    # MQ-2 or MQ-135 alert -> Fan MUST turn ON
    on_mq2, r_mq2 = evaluate_relay_hysteresis(
        temp_c=27.0,
        dht_ok=True,
        telemetry_age_s=1.0,
        prev_commanded_on=False,
        mq2_alert=True,
        emergency_only=True,
    )
    assert on_mq2 is True
    assert r_mq2 == "EMERGENCY_FAN_ON"

    # Stale telemetry still forces SAFE OFF even if emergency_only=True
    on_stale, r_stale = evaluate_relay_hysteresis(
        temp_c=31.0,
        dht_ok=True,
        telemetry_age_s=10.0,
        prev_commanded_on=True,
        emergency_active=True,
        emergency_only=True,
    )
    assert on_stale is False
    assert r_stale == "SAFE_OFF_STALE_TELEMETRY"


def test_hardware_controller_drives_uno_fan_only_on_emergency_or_red_blink(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        SMARTROOM_MODE="hardware",
        HARDWARE_TRANSPORT="serial",
        SMARTROOM_AUTH_ENABLED=False,
        ALLOW_RELAY_ACTIVATION=True,
        RELAY_DRY_TEST_ONLY=False,
        FAN_EMERGENCY_ONLY=True,
        DATABASE_PATH=str(tmp_path / "p33_hw.db"),
    )
    db = Database(Path(settings.database_path))
    ctrl = RoomController(settings, db)
    bridge = ctrl.serial_bridge
    assert bridge.actuator_locked is False

    fake_uno = MagicMock()
    fake_uno.is_open = True
    bridge._uno_ser = fake_uno
    bridge.uno_connected = True
    bridge.esp32_connected = True
    bridge.esp32_last_rx_ts = 1e12
    bridge.min_fan_run_seconds = 0.0
    bridge.latest_esp32 = {
        "dht_ok": True,
        "temp_c": 32.0,
        "hum_pct": 35.0,
        "mq_raw": 270,
        "mq_diag": "OK_UNCALIBRATED",
        "mq_alert": False,
        "mq2_raw": 295,
        "mq2_diag": "OK_UNCALIBRATED",
        "mq2_alert": False,
        "pir": 0,
        "pir_ready": True,
        "led_color": "GREEN",
        "red_led_mode": "AUTO",
    }

    # 1. Normal 32C room -> Fan stays OFF
    asyncio.run(ctrl.step())
    bridge._last_uno_heartbeat = 0.0
    bridge._drive_uno_relay_dry_test(9e11)
    assert bridge.relay_commanded is False
    assert bridge.relay_reason == "NORMAL_NO_EMERGENCY_OFF"

    # 2. Emergency / Red LED blinking (e.g., critical gas or blinking Red) -> Fan turns ON
    bridge.latest_esp32["led_color"] = "RED"
    bridge.latest_esp32["mq2_alert"] = True
    asyncio.run(ctrl.step())
    bridge._last_uno_heartbeat = 0.0
    bridge._drive_uno_relay_dry_test(9e11 + 5.0)
    assert bridge.relay_commanded is True
    assert bridge.relay_reason == "EMERGENCY_FAN_ON"

    # 3. Red LED manually set to BLINK -> Fan stays ON
    bridge.latest_esp32["mq2_alert"] = False
    bridge.latest_esp32["led_color"] = "GREEN"
    bridge.latest_esp32["red_led_mode"] = "BLINK"
    bridge._last_uno_heartbeat = 0.0
    bridge._drive_uno_relay_dry_test(9e11 + 10.0)
    assert bridge.relay_commanded is True
    assert bridge.relay_reason == "EMERGENCY_FAN_ON"

    # 4. Return to normal -> Fan turns OFF
    bridge.latest_esp32["red_led_mode"] = "AUTO"
    asyncio.run(ctrl.step())
    bridge._last_uno_heartbeat = 0.0
    bridge._drive_uno_relay_dry_test(9e11 + 15.0)
    assert bridge.relay_commanded is False
    assert bridge.relay_reason == "NORMAL_NO_EMERGENCY_OFF"


def test_simulation_automation_engine_emergency_only_fan() -> None:
    eng = AutomationEngine(min_fan_run_seconds=0.0, emergency_only=True, critical_temp_c=38.0)
    rules = dict(DEFAULT_RULES)

    # Normal 32C -> Fan OFF
    d_norm = eng.evaluate(
        {"auto_mode": True, "temperature_c": 32.0, "gas_relative_pct": 12.0, "led_color": "GREEN", "red_led_mode": "AUTO"},
        rules,
        now_ts=10.0,
    )
    assert d_norm["fan_on"] is False

    # MQ-2 emergency -> RED + Fan ON
    d_em = eng.evaluate(
        {"auto_mode": True, "temperature_c": 29.0, "gas_relative_pct": 12.0, "mq2_relative_pct": 60.0, "led_color": "RED", "red_led_mode": "AUTO"},
        rules,
        now_ts=20.0,
    )
    assert d_em["fan_on"] is True


def test_exhaust_fan_15s_purge_and_immediate_transition_and_continuous_d5_alarm(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        SMARTROOM_MODE="hardware",
        HARDWARE_TRANSPORT="serial",
        SMARTROOM_AUTH_ENABLED=False,
        ALLOW_RELAY_ACTIVATION=True,
        RELAY_DRY_TEST_ONLY=False,
        FAN_EMERGENCY_ONLY=True,
        DATABASE_PATH=str(tmp_path / "p33_purge.db"),
    )
    db = Database(Path(settings.database_path))
    ctrl = RoomController(settings, db)
    bridge = ctrl.serial_bridge
    assert bridge.min_fan_run_seconds == 15.0

    writes: list[bytes] = []

    class FakeUno:
        is_open = True
        in_waiting = 0

        def write(self, data: bytes) -> None:
            writes.append(data)

        def flush(self) -> None:
            return None

    bridge._uno_ser = FakeUno()
    bridge.uno_connected = True
    bridge.esp32_connected = True
    bridge.esp32_last_rx_ts = 1e12
    bridge.latest_esp32 = {
        "dht_ok": True,
        "temp_c": 30.5,
        "hum_pct": 40.0,
        "mq_raw": 250,
        "mq_alert": False,
        "mq2_raw": 250,
        "mq2_alert": False,
        "led_color": "GREEN",
        "red_led_mode": "AUTO",
    }

    # Establish heartbeat at t=100 -> FAN_OFF
    bridge._drive_uno_relay_dry_test(100.0)
    assert bridge.relay_commanded is False
    assert writes[-1] == b"FAN_OFF\n"

    # Smoke spike 0.2s later (before 2s heartbeat interval!) -> MUST switch FAN_ON immediately
    bridge.latest_esp32["mq2_alert"] = True
    bridge.latest_esp32["led_color"] = "RED"
    bridge._drive_uno_relay_dry_test(100.2)
    assert bridge.relay_commanded is True
    assert writes[-1] == b"FAN_ON\n"

    # Smoke continues for 40s, then clears at t=140 -> MUST hold ON for 15s purge (at t=150 still ON, at t=155.5 OFF)
    bridge._drive_uno_relay_dry_test(140.0)
    assert bridge.relay_commanded is True
    bridge.latest_esp32["mq2_alert"] = False
    bridge.latest_esp32["led_color"] = "GREEN"
    bridge._drive_uno_relay_dry_test(150.0)
    assert bridge.relay_commanded is True
    assert bridge.relay_reason == "FAN_MIN_RUN_HOLD_5S"

    bridge._drive_uno_relay_dry_test(155.5)
    assert bridge.relay_commanded is False
    assert bridge.relay_reason == "NORMAL_NO_EMERGENCY_OFF"
    assert writes[-1] == b"FAN_OFF\n"

    # Verify ESP32 firmware includes continuous non-blocking D5 auto-alarm tied to Red alert
    ino = (
        Path(__file__).resolve().parents[1]
        / "firmware"
        / "component_tests"
        / "16_jarvis_v2_triled_mq2_oled"
        / "16_jarvis_v2_triled_mq2_oled.ino"
    ).read_text(encoding="utf-8")
    assert "updateD5AutoAlarm(now, redAlertNow);" in ino
    assert "d5AutoAlarmActive" in ino
