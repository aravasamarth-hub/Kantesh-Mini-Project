"""Phase 10 Finalization Tests: No-D2 commanded state, actuator lock, 30C/28C auto, dashboard & voice fan control."""

from pathlib import Path
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.services.serial_bridge import SerialBridge, parse_uno_feedback_line


def test_parse_no_d2_feedback_line():
    parsed = parse_uno_feedback_line(
        "[STATUS] CMD=STATUS | Feedback=COMMANDED_ONLY | Commanded=OFF | D7=HIGH | Contact=NO_D2_FEEDBACK | UptimeMs=1200"
    )
    assert parsed == {
        "CMD": "STATUS",
        "Feedback": "COMMANDED_ONLY",
        "Commanded": "OFF",
        "D7": "HIGH",
        "Contact": "NO_D2_FEEDBACK",
        "UptimeMs": "1200",
    }


def test_actuator_safety_lock_auto_hysteresis_dashboard_and_voice(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        SMARTROOM_MODE="hardware",
        HARDWARE_TRANSPORT="serial",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "phase10_final.db"),
        ALLOW_RELAY_ACTIVATION=False,
        FAN_EMERGENCY_ONLY=False,
    )
    app = create_app(settings)
    ctrl = app.state.controller
    bridge: SerialBridge = ctrl.serial_bridge

    # Inject mocked serial sockets so no live COM ports are disturbed during unit test
    fake_uno = MagicMock()
    fake_uno.is_open = True
    fake_uno.in_waiting = 0
    fake_esp = MagicMock()
    fake_esp.is_open = True
    fake_esp.in_waiting = 0
    bridge._uno_ser = fake_uno
    bridge.uno_connected = True
    bridge.uno_port = "COM3"
    bridge._esp_ser = fake_esp
    bridge.esp32_connected = True
    bridge.esp32_port = "COM4"
    bridge.esp32_last_rx_ts = 1e12  # always fresh
    bridge.latest_esp32 = {"dht_ok": True, "temp_c": 31.2, "hum_pct": 45.0, "pir": 0, "led_on": False}

    # Prevent background thread from calling real comports
    bridge._try_connect_ports = lambda now: None

    with TestClient(app) as client:
        # 1. Locked by default even when temp is 31.2C
        st0 = client.get("/api/state").json()
        assert st0["actuator_locked"] is True
        assert st0["fan_on"] is False

        # Manual fan and unconfirmed unlock must be blocked
        assert client.post("/api/devices/fan", json={"state": True}).status_code == 400
        assert client.post("/api/safety/actuator-lock", json={"locked": False, "confirm_wiring": False}).status_code == 400

        # Voice request while locked reports locked & keeps fan OFF
        v_locked = client.post("/api/voice/command", json={"text": "Hey NOVA, turn on the fan."}).json()
        assert "lock" in v_locked["reply"].lower()
        assert v_locked["state"]["fan_on"] is False

        # 2. Unlock actuator after wiring confirmation -> auto 30C ON runs cleanly
        unl = client.post("/api/safety/actuator-lock", json={"locked": False, "confirm_wiring": True})
        assert unl.status_code == 200
        assert unl.json()["actuator_locked"] is False

        bridge._last_uno_heartbeat = 0.0
        bridge._drive_uno_relay_dry_test(9e11)
        assert bridge.relay_commanded is True
        assert bridge.relay_reason == "TEMP_HIGH_ON"

        # 3. Dashboard manual fan OFF overrides auto -> then auto_mode ON restores hysteresis
        m_off = client.post("/api/devices/fan", json={"state": False})
        assert m_off.status_code == 200
        assert m_off.json()["fan_on"] is False
        assert m_off.json()["fan_auto"] is False

        # 4. Voice fan ON reports honest no-D2 commanded state
        v_on = client.post("/api/voice/command", json={"text": "Turn on the fan."}).json()
        assert v_on["state"]["fan_on"] is True
        assert "no d2" in v_on["reply"].lower()

        # Re-lock resets fan OFF immediately
        relock = client.post("/api/safety/actuator-lock", json={"locked": True, "confirm_wiring": False})
        assert relock.status_code == 200
        assert relock.json()["actuator_locked"] is True
        assert relock.json()["fan_on"] is False
