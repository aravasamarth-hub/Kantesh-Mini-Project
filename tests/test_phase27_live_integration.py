"""Phase 27 regression tests for 5-page OLED, Tri-LED, MQ-2 diagnostics, and UNO polarity metadata."""

from pathlib import Path
from backend.config import Settings
from backend.database.db import Database
from backend.services.room_controller import RoomController
from backend.services.serial_bridge import parse_uno_feedback_line
from voice_assistant.command_parser import parse_command


def _make_controller(tmp_path: Path, mode: str = "hardware") -> RoomController:
    settings = Settings(
        smartroom_mode=mode,
        database_path=str(tmp_path / "p27.db"),
        auth_enabled=False,
        allow_relay_activation=False,
        allow_buzzer_activation=False,
    )
    db = Database(settings.resolved_db_path)
    return RoomController(settings, db)


def test_uno_polarity_and_error_counters(tmp_path: Path) -> None:
    parsed = parse_uno_feedback_line(
        "[STATUS] CMD=STATUS | Feedback=COMMANDED_ONLY | Commanded=OFF | Polarity=ACTIVE_HIGH | D7=LOW | Contact=NO_D2_FEEDBACK"
    )
    assert parsed is not None
    assert parsed["Polarity"] == "ACTIVE_HIGH"
    assert parsed["Commanded"] == "OFF"

    ctrl = _make_controller(tmp_path)
    snap = ctrl.serial_bridge.snapshot()
    assert snap["serial_error_count"] == 0
    assert snap["brownout_count"] == 0
    assert snap["uno_firmware_polarity"] == "UNKNOWN"


def test_oled_five_pages_and_voice_intents(tmp_path: Path) -> None:
    ctrl = _make_controller(tmp_path, mode="simulation")
    sent: list[str] = []
    ctrl.serial_bridge.send_esp32_command = lambda cmd: sent.append(cmd) or True  # type: ignore[method-assign]
    for cmd in ("OLED_PAGE_0", "OLED_PAGE_1", "OLED_PAGE_2", "OLED_PAGE_3", "OLED_PAGE_4", "OLED_AUTO"):
        assert ctrl.serial_bridge.set_oled(cmd) is True
    assert sent == ["OLED_PAGE_0", "OLED_PAGE_1", "OLED_PAGE_2", "OLED_PAGE_3", "OLED_PAGE_4", "OLED_AUTO"]

    assert parse_command("Show fan on OLED").intent == "oled_page_3"
    assert parse_command("OLED page 5").intent == "oled_page_4"
    assert parse_command("Auto rotate OLED").intent == "oled_auto"


def test_mq2_persistent_zero_and_node01_label(tmp_path: Path) -> None:
    ctrl = _make_controller(tmp_path)
    locs = {n["node_id"]: n for n in ctrl.db.list_locations()}
    assert "room_1" in locs
    assert "NODE_01" in locs["room_1"]["label"]

    ctrl.serial_bridge.esp32_connected = True
    ctrl.serial_bridge.esp32_last_rx_ts = 1e12
    ctrl.serial_bridge.latest_esp32 = {
        "board": "jarvis-esp32-v2-phase27",
        "temp_c": 31.2,
        "hum_pct": 42.5,
        "dht_ok": True,
        "mq_raw": 420,
        "mq_mv": 360,
        "mq_diag": "OK_UNCALIBRATED",
        "mq2_raw": 0,
        "mq2_mv": 0,
        "mq2_diag": "PERSISTENT_ZERO",
        "pir": 0,
        "pir_ready": True,
        "led_color": "GREEN",
        "led_mode": "AUTO",
    }
    import asyncio
    import time
    ctrl.serial_bridge.esp32_last_rx_ts = time.time()
    state = asyncio.run(ctrl.step())
    assert state["sensor_health"]["mq2_gas"]["ok"] is False
    assert state["emergency_active"] is False


def test_small_spike_fan_4beeps_and_red_recovery(tmp_path: Path) -> None:
    from backend.services.serial_bridge import evaluate_relay_hysteresis
    import asyncio, time

    # Even below 30C, small ESP32 relative spike (mq_alert=True) commands Fan ON
    fan_on, reason = evaluate_relay_hysteresis(
        temp_c=26.5, dht_ok=True, telemetry_age_s=1.0, prev_commanded_on=False, mq_alert=True
    )
    assert fan_on is True
    assert reason == "AIR_SPIKE_FAN_ON"

    ctrl = _make_controller(tmp_path)
    beep_calls: list[tuple[int, int]] = []
    ctrl.laptop_buzzer._beep_fn = lambda f, d: beep_calls.append((f, d))  # type: ignore[method-assign]
    ctrl.serial_bridge.esp32_connected = True
    ctrl.serial_bridge.esp32_last_rx_ts = time.time()
    ctrl.serial_bridge.latest_esp32 = {
        "board": "jarvis-esp32-v2-phase27",
        "temp_c": 26.5,
        "hum_pct": 50.0,
        "dht_ok": True,
        "mq_raw": 280,
        "mq_mv": 390,
        "mq_diag": "OK_UNCALIBRATED",
        "mq_alert": True,
        "pir": 0,
        "pir_ready": True,
        "led_color": "RED",
        "led_mode": "AUTO",
    }
    st1 = asyncio.run(ctrl.step())
    assert st1["led_color"] == "RED"
    time.sleep(0.15)
    assert ctrl._spike_beeped is True

    # Recover back to normal
    ctrl.serial_bridge.latest_esp32["mq_alert"] = False
    ctrl.serial_bridge.latest_esp32["mq_raw"] = 215
    ctrl.serial_bridge.latest_esp32["led_color"] = "GREEN"
    st2 = asyncio.run(ctrl.step())
    assert st2["led_color"] == "GREEN"
    assert ctrl._spike_beeped is False


def test_fan_minimum_one_minute_runtime() -> None:
    from backend.services.serial_bridge import evaluate_relay_hysteresis
    from backend.automation.engine import AutomationEngine
    from backend.database.db import DEFAULT_RULES

    # Within 60s of turning ON, dropping below 28C holds Fan ON
    on_hold, reason_hold = evaluate_relay_hysteresis(
        temp_c=27.0,
        dht_ok=True,
        telemetry_age_s=1.0,
        prev_commanded_on=True,
        prev_on_duration_s=22.0,
        min_on_seconds=60.0,
    )
    assert on_hold is True
    assert reason_hold == "FAN_MIN_RUN_HOLD_38S"

    # After >= 60s, Fan cleanly shuts OFF at <= 28C
    off_done, reason_done = evaluate_relay_hysteresis(
        temp_c=27.0,
        dht_ok=True,
        telemetry_age_s=1.0,
        prev_commanded_on=True,
        prev_on_duration_s=61.0,
        min_on_seconds=60.0,
    )
    assert off_done is False
    assert reason_done == "TEMP_LOW_OFF"

    # AutomationEngine with 60s hold also holds fan ON until 1 minute passes
    eng = AutomationEngine(min_fan_run_seconds=60.0)
    rules = dict(DEFAULT_RULES)
    assert eng.evaluate({"auto_mode": True, "temperature_c": 31.0}, rules, now_ts=100.0)["fan_on"] is True
    assert eng.evaluate({"auto_mode": True, "temperature_c": 26.0}, rules, now_ts=130.0)["fan_on"] is True
    assert eng.evaluate({"auto_mode": True, "temperature_c": 26.0}, rules, now_ts=161.0)["fan_on"] is False
