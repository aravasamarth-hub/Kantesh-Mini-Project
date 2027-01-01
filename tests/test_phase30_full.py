"""Phase 30 comprehensive automated verification tests:
- Fan display-only label inversion (Turn ON <-> Turn OFF) without modifying UNO firmware, serial, or backend logic
- Unsupported pre-Phase-30 firmware detection returning HTTP 409 honestly (Red/Green/All LEDs)
- Phase 30 ESP32 firmware independent tri-LED commands, GPIO19 isolation, D5 vs GPIO25 separation, OLED_PREV
- All 8 LED combinations, BLINK/TEST/SEQUENCE modes, manual Yellow OFF overrides PIR motion, manual Red != emergency
- Independent OLED, Buzzer D5, Fan, Tri-LED, AUTOMATIC/MANUAL/MIXED modes, Restore All Automation
- Unlock Controls /api/auth/status check, /api/sensors/{sensor}/refresh, state_seq anti-stale guard, & voice commands
"""

from __future__ import annotations

import itertools
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _settings(tmp_path: Path, **overrides) -> Settings:
    cfg = {
        "SMARTROOM_MODE": "simulation",
        "SMARTROOM_AUTH_ENABLED": False,
        "DATABASE_PATH": str(tmp_path / "p30.db"),
        "ALLOW_RELAY_ACTIVATION": False,
    }
    cfg.update(overrides)
    return Settings(_env_file=None, **cfg)


def test_fan_display_only_inversion_preserves_backend_and_firmware():
    html = (PROJECT_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    app_js = (PROJECT_ROOT / "frontend" / "js" / "app.js").read_text(encoding="utf-8")
    ino = (
        PROJECT_ROOT / "firmware" / "component_tests" / "14_uno_combined_controller" / "14_uno_combined_controller.ino"
    ).read_text(encoding="utf-8")

    # UNO firmware polarity fixed to ACTIVE_LOW matching physical relay module 1:1
    assert "const bool RELAY_ACTIVE_LOW = true;" in ino
    # One shared display mapper in frontend without polarity inversion
    assert "function getFanDisplayState(s)" in app_js
    assert "const displayedOn = (unavailable || !hasRaw) ? false : rawCmdOn;" in app_js
    # Aligned button labels matching data-device / data-val handlers
    assert 'id="ctrl-fan-on-btn" data-device="fan" data-val="true" data-state-role="fan-display-on" aria-label="Turn ON cooling fan">Turn ON</button>' in html
    assert 'id="ctrl-fan-off-btn" data-device="fan" data-val="false" data-state-role="fan-display-off" aria-label="Turn OFF cooling fan">Turn OFF</button>' in html


def test_esp32_phase30_firmware_has_independent_leds_and_no_gpio19_conflict():
    ino = (
        PROJECT_ROOT / "firmware" / "component_tests" / "16_jarvis_v2_triled_mq2_oled" / "16_jarvis_v2_triled_mq2_oled.ino"
    ).read_text(encoding="utf-8")
    assert '"jarvis-esp32-v3-phase30"' in ino
    for tok in (
        "LED_GREEN_ON", "LED_GREEN_OFF", "LED_GREEN_AUTO", "LED_GREEN_BLINK", "LED_GREEN_TEST",
        "LED_YELLOW_ON", "LED_YELLOW_OFF", "LED_YELLOW_AUTO", "LED_YELLOW_BLINK", "LED_YELLOW_TEST",
        "LED_RED_ON", "LED_RED_OFF", "LED_RED_AUTO", "LED_RED_BLINK", "LED_RED_TEST",
        "LED_ALL_ON", "LED_ALL_OFF", "LED_ALL_AUTO", "LED_TEST_SEQUENCE",
        "OLED_PREV", "D5_BEEP1", "D5_AUTO", '"oled_auto"', '"d5_on"', '"d5_mode"',
    ):
        assert tok in ino
    assert "constexpr uint8_t LED_RED_PIN = 19;" in ino
    # Pin 19 used exclusively by LED_RED_PIN (no other pin constant uses 19)
    pin19_decls = [ln for ln in ino.splitlines() if ("PIN" in ln or "#define" in ln) and " 19" in ln]
    assert len(pin19_decls) == 1


def test_unsupported_pre_phase30_firmware_fails_honestly_with_409(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        SMARTROOM_MODE="hardware",
        HARDWARE_TRANSPORT="serial",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "p30_hw.db"),
    )
    app = create_app(settings)
    bridge = app.state.controller.serial_bridge
    bridge._try_connect_ports = lambda now: None

    class FakeEspSer:
        is_open = True
        in_waiting = 0
        def write(self, data: bytes) -> None:
            return None
        def flush(self) -> None:
            return None

    bridge._esp_ser = FakeEspSer()
    bridge.esp32_connected = True
    bridge.esp32_last_rx_ts = 9e9
    bridge.installed_board = "jarvis-esp32-v2-phase27"
    bridge.latest_esp32 = {"board": "jarvis-esp32-v2-phase27", "temp_c": 29.0, "hum_pct": 50.0, "mq_raw": 200}
    app.state.controller.state["esp32_connected"] = True

    with TestClient(app) as client:
        assert bridge.esp32_supports_phase30_controls() is False
        res = client.post("/api/leds/red", json={"action": "on"})
        assert res.status_code == 409
        assert "Firmware command unsupported" in res.json()["detail"]

        # Once updated Phase 30 firmware telemetry arrives, independent Red control succeeds
        bridge.installed_board = "jarvis-esp32-v3-phase30"
        bridge.latest_esp32["board"] = "jarvis-esp32-v3-phase30"
        bridge.latest_esp32["green_led_on"] = True
        assert bridge.esp32_supports_phase30_controls() is True
        res_ok = client.post("/api/leds/red", json={"action": "on"})
        assert res_ok.status_code == 200
        assert res_ok.json()["red_led_on"] is True


def test_independent_controls_mixed_mode_eight_combos_and_restore(tmp_path: Path):
    app = create_app(_settings(tmp_path))
    with TestClient(app) as client:
        # Initial state is AUTOMATIC
        st0 = client.get("/api/state").json()
        assert st0["operating_mode"] == "AUTOMATIC"

        # Mixed mode combination: Fan=AUTO, Green=ON, Yellow=OFF, Red=OFF, Buzzer=OFF, OLED=ON
        client.post("/api/devices/fan_auto", json={"state": True})
        client.post("/api/leds/green", json={"action": "on"})
        client.post("/api/leds/yellow", json={"action": "off"})
        client.post("/api/leds/red", json={"action": "off"})
        st_mix = client.post("/api/buzzer/control", json={"action": "off"}).json()
        assert st_mix["operating_mode"] == "MIXED"
        assert st_mix["fan_auto"] is True
        assert st_mix["green_led_on"] is True
        assert st_mix["yellow_led_on"] is False
        assert st_mix["red_led_on"] is False
        assert st_mix["emergency_active"] is False

        # Trigger motion during Yellow OFF -> Manual OFF keeps Yellow OFF
        client.post("/api/simulation/trigger", json={"event": "motion"})
        st_after_mot = client.get("/api/state").json()
        assert st_after_mot["yellow_led_on"] is False
        assert st_after_mot["light_on"] is False

        # All 8 LED combinations
        for g_on, y_on, r_on in itertools.product([False, True], repeat=3):
            client.post("/api/leds/green", json={"action": "on" if g_on else "off"})
            client.post("/api/leds/yellow", json={"action": "on" if y_on else "off"})
            st = client.post("/api/leds/red", json={"action": "on" if r_on else "off"}).json()
            assert (st["green_led_on"], st["yellow_led_on"], st["red_led_on"]) == (g_on, y_on, r_on)
            # Manual red test NEVER triggers a false emergency
            assert st["emergency_active"] is False
            assert st["led_manual_test"] is r_on

        # Manual BLINK, TEST, SEQUENCE
        assert client.post("/api/leds/red", json={"action": "blink"}).json()["red_led_mode"] == "BLINK"
        assert client.post("/api/leds/green", json={"action": "test"}).json()["green_led_mode"] == "TEST"
        assert client.post("/api/leds/all", json={"action": "sequence"}).json()["red_led_mode"] == "TEST"

        # Independent OLED control
        st_o1 = client.post("/api/oled/control", json={"action": "page", "page": 3}).json()
        assert st_o1["oled_auto"] is False
        assert st_o1["oled_page"] == 3
        st_o2 = client.post("/api/oled/control", json={"action": "prev"}).json()
        assert st_o2["oled_page"] == 2
        st_o3 = client.post("/api/oled/control", json={"action": "next"}).json()
        assert st_o3["oled_page"] == 3
        st_o_off = client.post("/api/oled/control", json={"action": "off"}).json()
        assert st_o_off["oled_on"] is False

        # Buzzer actions including beep1, beep4, legacy GPIO25 unaffected
        st_b = client.post("/api/buzzer/control", json={"action": "beep1"}).json()
        assert st_b["legacy_gpio25_verified"] is False
        assert st_b["buzzer_auto"] is False
        assert st_b["state_seq"] > st_o_off["state_seq"]

        # MANUAL when all non-safety outputs are manual
        client.post("/api/devices/fan_auto", json={"state": False})
        st_man = client.post("/api/oled/control", json={"action": "prev"}).json()
        assert st_man["operating_mode"] == "MANUAL"

        # RESTORE ALL AUTOMATION -> AUTOMATIC
        st_rest = client.post("/api/system/restore-all-auto").json()
        assert st_rest["operating_mode"] == "AUTOMATIC"
        assert st_rest["fan_auto"] is True
        assert st_rest["green_led_mode"] == "AUTO"
        assert st_rest["yellow_led_mode"] == "AUTO"
        assert st_rest["red_led_mode"] == "AUTO"
        assert st_rest["buzzer_auto"] is True
        assert st_rest["oled_auto"] is True


def test_auth_status_sensor_refresh_and_phase30_voice_commands(tmp_path: Path):
    app = create_app(_settings(tmp_path, SMARTROOM_AUTH_ENABLED=True))
    with TestClient(app) as client:
        assert client.get("/api/auth/status").json()["authenticated"] is False
        login_res = client.post("/api/auth/login", json={"username": app.state.settings.admin_username, "password": app.state.settings.admin_password})
        assert login_res.status_code == 200
        tok = login_res.json()["access_token"]
        hdr = {"Authorization": f"Bearer {tok}"}
        assert client.get("/api/auth/status", headers=hdr).json()["authenticated"] is True

        for s_name in ("dht22", "pir", "mq135", "mq2"):
            r = client.post(f"/api/sensors/{s_name}/refresh", headers=hdr)
            assert r.status_code == 200
            assert r.json()["refreshed"] is True

        voice_cases = [
            ("Blink green LED", lambda d: d["state"]["green_led_mode"] == "BLINK"),
            ("Test red LED", lambda d: d["state"]["red_led_mode"] == "TEST"),
            ("Turn on all three LEDs", lambda d: d["state"]["green_led_on"] and d["state"]["yellow_led_on"] and d["state"]["red_led_on"]),
            ("Enable green LED automatic mode", lambda d: d["state"]["green_led_mode"] == "AUTO"),
            ("Turn off OLED", lambda d: d["state"]["oled_on"] is False),
            ("Turn on OLED", lambda d: d["state"]["oled_on"] is True),
            ("Show temperature on OLED", lambda d: d["state"]["oled_page"] == 0),
            ("Show gas readings on OLED", lambda d: d["state"]["oled_page"] == 1),
            ("Change OLED page", lambda d: d["state"]["oled_page"] == 2),
            ("Enable automatic display rotation", lambda d: d["state"]["oled_auto"] is True),
            ("Test buzzer", lambda d: d["intent"] == "buzzer_test"),
            ("Beep three times", lambda d: d["intent"] == "buzzer_test"),
            ("Silence buzzer", lambda d: d["state"]["buzzer_silenced"] is True),
        ]
        for phrase, pred in voice_cases:
            res = client.post("/api/voice/command", json={"text": phrase}, headers=hdr)
            assert res.status_code == 200, f"Voice error for '{phrase}': {res.text}"
            assert pred(res.json()), f"Predicate failed for '{phrase}'"
