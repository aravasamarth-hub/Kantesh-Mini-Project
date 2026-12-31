"""Phase 8 tests: Serial VID/PID verification, hysteresis dry test, SQLite/CSV, events, and safety gates."""

from pathlib import Path
from types import SimpleNamespace
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.database.db import Database
from backend.main import create_app
from backend.services.serial_bridge import (
    evaluate_relay_hysteresis,
    identify_serial_ports,
    parse_uno_feedback_line,
)


def test_identify_serial_ports_ignores_ch340_and_matches_vid_pid(monkeypatch):
    fake_ports = [
        SimpleNamespace(
            device="COM3",
            description="USB-SERIAL CH340 (COM3)",
            hwid="USB VID:PID=1A86:7523 SER=6&1234",
            vid=0x1A86,
            pid=0x7523,
            manufacturer="wch.cn",
        ),
        SimpleNamespace(
            device="COM4",
            description="Silicon Labs CP210x USB to UART Bridge (COM4)",
            hwid="USB VID:PID=10C4:EA60 SER=0001",
            vid=0x10C4,
            pid=0xEA60,
            manufacturer="Silicon Labs",
        ),
        SimpleNamespace(
            device="COM5",
            description="USB Serial Port (COM5)",
            hwid="USB VID:PID=0403:6001 SER=A5069RR4A",
            vid=0x0403,
            pid=0x6001,
            manufacturer="FTDI",
        ),
    ]
    monkeypatch.setattr("serial.tools.list_ports.comports", lambda: fake_ports)
    settings = Settings()
    detected = identify_serial_ports(settings)

    assert detected.esp32_port == "COM4"
    assert detected.uno_port == "COM5"
    assert len(detected.ignored_ports) == 1
    assert detected.ignored_ports[0]["device"] == "COM3"


def test_evaluate_relay_hysteresis_and_safe_release():
    # >= 30.0 -> ON
    on, reason = evaluate_relay_hysteresis(30.0, True, 1.0, prev_commanded_on=False)
    assert on is True and reason == "TEMP_HIGH_ON"

    # Between 28 and 30 -> hold True
    on, reason = evaluate_relay_hysteresis(29.1, True, 1.0, prev_commanded_on=True)
    assert on is True and reason == "HYSTERESIS_HOLD"

    # <= 28.0 -> OFF
    on, reason = evaluate_relay_hysteresis(28.0, True, 1.0, prev_commanded_on=True)
    assert on is False and reason == "TEMP_LOW_OFF"

    # Between 28 and 30 -> hold False
    on, reason = evaluate_relay_hysteresis(29.0, True, 1.0, prev_commanded_on=False)
    assert on is False and reason == "HYSTERESIS_HOLD"

    # Invalid DHT or stale telemetry -> immediate SAFE OFF
    on, reason = evaluate_relay_hysteresis(32.0, False, 1.0, prev_commanded_on=True)
    assert on is False and reason == "SAFE_OFF_INVALID_TEMP"

    on, reason = evaluate_relay_hysteresis(32.0, True, 9.5, prev_commanded_on=True)
    assert on is False and reason == "SAFE_OFF_STALE_TELEMETRY"


def test_parse_uno_feedback_line():
    parsed = parse_uno_feedback_line("[ACK] FAN_ON | Commanded=ON | Contact=CLOSED")
    assert parsed == {"Commanded": "ON", "Contact": "CLOSED"}

    parsed_pong = parse_uno_feedback_line("[PONG] CMD=PING | Armed=0 | Commanded=OFF | D7=HIGH | D2=HIGH | Contact=OPEN")
    assert parsed_pong == {"CMD": "PING", "Armed": "0", "Commanded": "OFF", "D7": "HIGH", "D2": "HIGH", "Contact": "OPEN"}

    parsed_wd = parse_uno_feedback_line("[WATCHDOG_TIMEOUT] Commanded=OFF | Contact=OPEN")
    assert parsed_wd == {"Commanded": "OFF", "Contact": "OPEN"}


def test_single_ch340_uno_fallback_when_ftdi_absent(monkeypatch):
    fake_ports = [
        SimpleNamespace(
            device="COM3",
            description="USB-SERIAL CH340 (COM3)",
            hwid="USB VID:PID=1A86:7523",
            vid=0x1A86,
            pid=0x7523,
            manufacturer="wch.cn",
        ),
        SimpleNamespace(
            device="COM4",
            description="Silicon Labs CP210x USB to UART Bridge (COM4)",
            hwid="USB VID:PID=10C4:EA60 SER=0001",
            vid=0x10C4,
            pid=0xEA60,
            manufacturer="Silicon Labs",
        ),
    ]
    monkeypatch.setattr("serial.tools.list_ports.comports", lambda: fake_ports)
    detected = identify_serial_ports(Settings(UNO_ALLOW_CH340_UNIFIED=True))
    assert detected.esp32_port == "COM4"
    assert detected.uno_port == "COM3"
    assert detected.uno_is_ch340 is True

    # Safety lock: allow_relay_activation defaults False
    assert Settings().allow_relay_activation is False


def test_phase8_sqlite_columns_and_csv_export(tmp_path: Path):
    db = Database(tmp_path / "phase8.db")
    db.insert_reading(
        {
            "mode": "hardware",
            "temperature_c": 30.4,
            "humidity_pct": 54.2,
            "gas_raw": 612,
            "gas_relative_pct": 14.9,
            "mq_mv": 493.1,
            "mq_diag": "RAW_OK",
            "motion_detected": True,
            "pir_ready": True,
            "light_on": True,
            "light_auto": True,
            "auto_off_rem_s": 28,
            "relay_commanded": True,
            "relay_contact_state": "CLOSED",
            "relay_dry_test": True,
            "esp32_connected": True,
            "sensor_health": {"dht_temperature": {"ok": True}},
        }
    )
    rows = db.get_history(limit=10, mode="hardware")
    assert len(rows) == 1
    assert rows[0]["mq_mv"] == 493.1
    assert rows[0]["relay_contact_state"] == "CLOSED"
    assert rows[0]["relay_dry_test"] is True

    csv_out = db.export_history_csv(limit=10, mode="hardware")
    assert "mq_mv,mq_diag,motion_detected,pir_ready" in csv_out
    assert "493.1,RAW_OK,True,True" in csv_out


def test_hardware_dry_test_blocks_manual_fan_and_exposes_events(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="hardware",
        HARDWARE_TRANSPORT="http",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "drytest.db"),
        ESP32_BASE_URL="http://127.0.0.1:59999",
        ESP32_TIMEOUT_SECONDS=0.2,
        RELAY_DRY_TEST_ONLY=True,
    )
    with TestClient(create_app(settings)) as client:
        st = client.get("/api/state").json()
        assert st["relay_dry_test"] is True
        assert st["physical_fan_running"] is False

        # Manual fan control must be blocked in hardware DRY TEST mode
        resp = client.post("/api/devices/fan", json={"state": True})
        assert resp.status_code == 400
        assert "DRY TEST" in resp.json()["detail"]

        # Events & CSV export endpoints return 200
        ev = client.get("/api/events")
        assert ev.status_code == 200
        assert "audit" in ev.json() and "alerts" in ev.json()

        csv_resp = client.get("/api/history/export.csv?mode=hardware")
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.headers["content-type"]
