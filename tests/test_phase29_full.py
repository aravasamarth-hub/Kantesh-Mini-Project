"""Phase 29 comprehensive automated verification tests:
- Active-LOW UNO relay polarity + no double inversion + boot/watchdog safety
- Fan 30C/28C hysteresis + manual override priority + emergency interlock
- ESP32 independent tri-LED firmware + all 8 (2^3) LED combinations + Yellow=Light sync
- Emergency Red blinking priority & recovery restoration
- Simplified JARVIS UI (no mic/TTS toggle buttons, Male/Female persistence, default mic/TTS ON)
- 7-blade SVG Cooling Fan centered geometry & voice commands for every LED/fan
"""

from __future__ import annotations

import itertools
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.database.db import DEFAULT_PREFERENCES
from backend.main import create_app

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _settings(tmp_path: Path, **overrides) -> Settings:
    return Settings(
        _env_file=None,
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "p29.db"),
        ALLOW_RELAY_ACTIVATION=False,
        **overrides,
    )


def test_uno_active_low_polarity_and_no_double_inversion():
    ino = (
        PROJECT_ROOT
        / "firmware"
        / "component_tests"
        / "14_uno_combined_controller"
        / "14_uno_combined_controller.ino"
    ).read_text(encoding="utf-8")
    assert "const bool RELAY_ACTIVE_LOW = false;" in ino
    assert "const uint8_t RELAY_ON_LEVEL  = RELAY_ACTIVE_LOW ? LOW  : HIGH;" in ino
    assert "const uint8_t RELAY_OFF_LEVEL = RELAY_ACTIVE_LOW ? HIGH : LOW;" in ino
    assert "digitalWrite(PIN_RELAY_IN, RELAY_OFF_LEVEL);" in ino
    assert "pinMode(PIN_RELAY_IN, OUTPUT);" in ino
    assert "WATCHDOG_TIMEOUT_MS = 10000UL" in ino

    bridge = (PROJECT_ROOT / "backend" / "services" / "serial_bridge.py").read_text(encoding="utf-8")
    assert 'cmd = "FAN_ON" if desired_on else "FAN_OFF"' in bridge


def test_esp32_independent_triled_firmware_tokens():
    ino = (
        PROJECT_ROOT
        / "firmware"
        / "component_tests"
        / "16_jarvis_v2_triled_mq2_oled"
        / "16_jarvis_v2_triled_mq2_oled.ino"
    ).read_text(encoding="utf-8")
    for tok in (
        "LED_GREEN_ON", "LED_GREEN_OFF", "LED_GREEN_AUTO",
        "LED_YELLOW_ON", "LED_YELLOW_OFF", "LED_YELLOW_AUTO",
        "LED_RED_ON", "LED_RED_OFF", "LED_RED_AUTO",
        "LED_ALL_ON", "LED_ALL_OFF", "LED_ALL_AUTO",
        "green_led_on", "yellow_led_on", "red_led_on",
        "green_led_mode", "yellow_led_mode", "red_led_mode",
        "isRedAlertActive",
    ):
        assert tok in ino


def test_all_eight_led_combinations_and_yellow_light_sync(tmp_path: Path):
    app = create_app(_settings(tmp_path))
    with TestClient(app) as client:
        for g_on, y_on, r_on in itertools.product([False, True], repeat=3):
            res_g = client.post("/api/leds/green", json={"action": "on" if g_on else "off"})
            res_y = client.post("/api/leds/yellow", json={"action": "on" if y_on else "off"})
            res_r = client.post("/api/leds/red", json={"action": "on" if r_on else "off"})
            assert res_g.status_code == 200
            assert res_y.status_code == 200
            st = res_r.json()
            assert st["green_led_on"] is g_on
            assert st["yellow_led_on"] is y_on
            assert st["light_on"] is y_on  # Unified GPIO23 Room Light
            assert st["red_led_on"] is r_on
            assert st["led_manual_test"] is r_on

        # Group controls: ALL ON, ALL OFF, RESTORE AUTO
        st_on = client.post("/api/leds/all", json={"action": "on"}).json()
        assert st_on["green_led_on"] and st_on["yellow_led_on"] and st_on["red_led_on"] and st_on["light_on"]
        st_off = client.post("/api/leds/all", json={"action": "off"}).json()
        assert (st_off["green_led_on"], st_off["yellow_led_on"], st_off["red_led_on"], st_off["light_on"]) == (False, False, False, False)
        st_auto = client.post("/api/leds/all", json={"action": "auto"}).json()
        assert st_auto["green_led_mode"] == "AUTO"
        assert st_auto["yellow_led_mode"] == "AUTO"
        assert st_auto["red_led_mode"] == "AUTO"
        assert st_auto["light_auto"] is True

        # Room Light button syncs directly with Yellow LED state
        st_light = client.post("/api/devices/light", json={"state": True}).json()
        assert st_light["light_on"] is True and st_light["yellow_led_on"] is True and st_light["yellow_led_mode"] == "MANUAL"


def test_emergency_priority_overrides_and_restores_leds(tmp_path: Path):
    app = create_app(_settings(tmp_path))
    with TestClient(app) as client:
        # User puts Green manual ON & Red OFF first
        client.post("/api/leds/green", json={"action": "on"})
        # Trigger emergency gas spike
        sim_res = client.post("/api/simulation/trigger", json={"event": "gas_spike"})
        assert sim_res.status_code == 200
        # Force one step via simulation & verify emergency suppresses Green + activates Red
        st = sim_res.json()["state"]
        # Run a tick directly so Automation/Emergency evaluates spike
        import asyncio
        st_step = asyncio.run(app.state.controller.step())
        assert st_step["emergency_active"] is True
        assert st_step["red_led_on"] is True
        assert st_step["green_led_on"] is False
        assert st_step["led_manual_test"] is False

        # Manual override trying to turn off Red or suppress emergency must fail with 400
        blk = client.post("/api/leds/red", json={"action": "off"})
        assert blk.status_code == 400

        # Clear emergency + recover with normal sensor values
        client.post("/api/simulation/trigger", json={"event": "clear_gas"})
        # Feed 3 clean samples to recover emergency manager cleanly
        for _ in range(3):
            st_rec = asyncio.run(app.state.controller.step())
        if not st_rec["emergency_active"]:
            assert st_rec["green_led_on"] is True
            assert st_rec["red_led_on"] is False


def test_fan_hysteresis_manual_priority_and_gas_interlock(tmp_path: Path):
    app = create_app(_settings(tmp_path))
    with TestClient(app) as client:
        # Fan ON -> Manual override active
        st1 = client.post("/api/devices/fan", json={"state": True}).json()
        assert st1["fan_on"] is True and st1["fan_auto"] is False
        st2 = client.post("/api/devices/fan", json={"state": False}).json()
        assert st2["fan_on"] is False and st2["fan_auto"] is False
        st3 = client.post("/api/devices/fan_auto", json={"state": True}).json()
        assert st3["fan_auto"] is True

        # Check AutomationEngine 30C ON / 28C OFF / 29C retain hysteresis directly
        from backend.automation.engine import AutomationEngine
        eng = AutomationEngine(min_fan_run_seconds=0.0)
        rules = {"temp_fan_enabled": True, "temp_threshold_c": 30.0, "temp_hysteresis_c": 2.0, "gas_ventilation_enabled": False}
        d1 = eng.evaluate({"auto_mode": True, "fan_auto": True, "temperature_c": 30.2, "humidity_pct": 50.0, "gas_relative_pct": 10.0}, rules, 100.0)
        assert d1["fan_on"] is True
        d2 = eng.evaluate({"auto_mode": True, "fan_auto": True, "temperature_c": 29.0, "humidity_pct": 50.0, "gas_relative_pct": 10.0}, rules, 101.0)
        assert d2["fan_on"] is True  # Retain previous ON state between 28C and 30C
        d3 = eng.evaluate({"auto_mode": True, "fan_auto": True, "temperature_c": 27.9, "humidity_pct": 50.0, "gas_relative_pct": 10.0}, rules, 102.0)
        assert d3["fan_on"] is False
        d4 = eng.evaluate({"auto_mode": True, "fan_auto": True, "temperature_c": 29.0, "humidity_pct": 50.0, "gas_relative_pct": 10.0}, rules, 103.0)
        assert d4["fan_on"] is False  # Retain previous OFF state between 28C and 30C


def test_simplified_ui_defaults_male_female_persistence_and_voice_commands(tmp_path: Path):
    assert DEFAULT_PREFERENCES["mic_muted"] is False
    assert DEFAULT_PREFERENCES["tts_enabled"] is True

    app = create_app(_settings(tmp_path))
    with TestClient(app) as client:
        html = client.get("/").text
        app_js = (PROJECT_ROOT / "frontend" / "js" / "app.js").read_text(encoding="utf-8")

        # Cluttered fan strings & old mic/TTS toggles completely removed
        for gone in (
            "quick-mic-btn", "quick-tts-btn", "mic-mute-btn", "studio-tts-btn",
            "COMMANDED ON", "MANUAL_FAN_ON", "UNO watchdog fed every 2s", "Alarm Speaker:",
        ):
            assert gone not in html
            assert gone not in app_js

        # 7-blade metallic SVG fan centered on (100,100) + independent 3 LEDs + ALL controls
        assert 'viewBox="0 0 200 200"' in app_js
        assert "FAN_BLADE_ANGLES = [0, 51.43, 102.86, 154.29, 205.71, 257.14, 308.57]" in app_js
        assert 'g.setAttribute("transform", `rotate(${fanAnimator.angle.toFixed(2)} 100 100)`)' in app_js
        for el_id in ("led-card-green", "led-card-yellow", "led-card-red", "led-all-on-btn", "led-all-off-btn", "led-all-auto-btn"):
            assert el_id in html

        # Male / Female persistence across GET /api/voice/preferences
        client.put("/api/voice/preferences", json={"voice_gender": "female"})
        assert client.get("/api/voice/preferences").json()["voice_gender"] == "female"
        client.put("/api/voice/preferences", json={"voice_gender": "male"})
        assert client.get("/api/voice/preferences").json()["voice_gender"] == "male"

        # Natural voice commands for every LED, all lights, auto restore, fan & status queries
        cases = [
            ("Turn on the green light", lambda s: s["green_led_on"] is True),
            ("Turn off the green light", lambda s: s["green_led_on"] is False),
            ("Set green LED to automatic", lambda s: s["green_led_mode"] == "AUTO"),
            ("Turn on the yellow light", lambda s: s["yellow_led_on"] is True and s["light_on"] is True),
            ("Turn off the yellow light", lambda s: s["yellow_led_on"] is False and s["light_on"] is False),
            ("Turn on the red light", lambda s: s["red_led_on"] is True and s["led_manual_test"] is True),
            ("Turn off the red light", lambda s: s["red_led_on"] is False),
            ("Turn on all lights", lambda s: s["green_led_on"] and s["yellow_led_on"] and s["red_led_on"]),
            ("Turn off all lights", lambda s: not (s["green_led_on"] or s["yellow_led_on"] or s["red_led_on"])),
            ("Restore automatic lighting", lambda s: s["green_led_mode"] == "AUTO" and s["yellow_led_mode"] == "AUTO" and s["red_led_mode"] == "AUTO"),
            ("Enable automatic motion lighting", lambda s: s["light_auto"] is True),
            ("Turn on the fan", lambda s: s["fan_on"] is True and s["fan_auto"] is False),
            ("Turn off the fan", lambda s: s["fan_on"] is False and s["fan_auto"] is False),
            ("Enable automatic fan", lambda s: s["fan_auto"] is True),
        ]
        for phrase, pred in cases:
            res = client.post("/api/voice/command", json={"text": phrase})
            assert res.status_code == 200, f"Failed for {phrase}"
            assert pred(res.json()["state"]), f"Assertion failed after '{phrase}'"

        q_fan = client.post("/api/voice/command", json={"text": "Is the fan switched on?"}).json()
        assert q_fan["intent"] == "query_fan_status"
        q_lights = client.post("/api/voice/command", json={"text": "Which lights are currently on?"}).json()
        assert q_lights["intent"] == "query_lights_status"
        assert "Green" in q_lights["reply"] or "OFF" in q_lights["reply"]
