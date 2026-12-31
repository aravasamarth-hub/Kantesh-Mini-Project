"""Phase 13 Tests: ESP32 GPIO25 Buzzer Safety Gate, Voice Intents, Non-Blocking Firmware & Dashboard Sync."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import PROJECT_ROOT, Settings
from backend.main import create_app
from voice_assistant.command_parser import parse_command


def test_esp32_firmware_gpio25_no_conflict_and_safety_gate():
    ino_path = PROJECT_ROOT / "firmware" / "component_tests" / "13_nova_esp32_serial_bridge" / "13_nova_esp32_serial_bridge.ino"
    src = ino_path.read_text(encoding="utf-8")

    # Confirm pin allocations have no conflict and GPIO25 is assigned to buzzer
    pins = {
        "DHT_PIN": "4",
        "OLED_SDA": "21",
        "OLED_SCL": "22",
        "LED_PIN": "23",
        "BUZZER_PIN": "25",
        "PIR_PIN": "27",
        "MQ135_PIN": "32",
    }
    for macro, val in pins.items():
        assert re.search(rf"#define\s+{macro}\s+{val}\b", src), f"Missing or altered pin {macro}={val}"

    # Safety gate must keep GPIO25 de-energized until electrical compatibility is verified
    assert re.search(r"#define\s+BUZZER_GPIO_VERIFIED\s+false\b", src)
    assert src.index("digitalWrite(BUZZER_PIN, LOW);") < src.index("pinMode(BUZZER_PIN, OUTPUT);")

    # Non-blocking beep & timeout checks
    assert "BUZZER_MAX_ON_MS" in src
    assert "BUZZER_BEEP_ON_MS" in src
    assert "BUZZER_BEEP_OFF_MS" in src
    assert "updateBuzzerNonBlocking" in src
    for cmd in ("BUZZER_ON", "BUZZER_OFF", "BUZZER_SILENCE", "BUZZER_BEEP3", "BUZZER_TEST"):
        assert cmd in src

    # Ensure Arduino UNO firmware was not disturbed
    uno_src = (PROJECT_ROOT / "firmware" / "component_tests" / "14_uno_combined_controller" / "14_uno_combined_controller.ino").read_text(encoding="utf-8")
    assert "PIN_RELAY_IN = 7" in uno_src


def test_buzzer_voice_commands_and_silence_disambiguation():
    assert parse_command("Jarvis, turn on the buzzer").intent == "buzzer_on"
    assert parse_command("Jarvis, turn off the buzzer").intent == "buzzer_off"
    assert parse_command("Jarvis, silence the alarm").intent == "buzzer_silence"
    assert parse_command("Jarvis, test the buzzer").intent == "buzzer_test"
    # Plain "silence" without buzzer/alarm must still stop TTS speaking
    assert parse_command("Jarvis, silence").intent == "stop_speaking"


def test_laptop_speaker_winsound_buzzer_async_voice_and_hardware_isolation(tmp_path: Path):
    import time
    from backend.services.laptop_buzzer import LaptopBuzzerService

    # 1. Verify LaptopBuzzerService (winsound backend) continuous, beep3, off, silence asynchronously
    beeps: list[tuple[int, int]] = []
    svc = LaptopBuzzerService(beep_fn=lambda f, d: beeps.append((f, d)), max_continuous_s=5.0)

    s_on = svc.start_continuous(source="test")
    assert s_on["buzzer_on"] is True
    assert s_on["buzzer_mode"] == "ON"
    assert s_on["buzzer_output_device"] == "Laptop Speaker"
    time.sleep(0.25)
    assert len(beeps) >= 1

    s_off = svc.stop(silenced=False)
    assert s_off["buzzer_on"] is False
    assert s_off["buzzer_mode"] == "OFF"

    beeps.clear()
    s_test = svc.start_beep3(source="test")
    assert s_test["buzzer_on"] is True
    assert s_test["buzzer_mode"] == "BEEP3"
    time.sleep(1.1)
    assert len(beeps) == 3
    assert svc.snapshot()["buzzer_on"] is False
    assert svc.snapshot()["buzzer_mode"] == "OFF"

    s_sil = svc.stop(silenced=True)
    assert s_sil["buzzer_on"] is False
    assert s_sil["buzzer_silenced"] is True
    assert s_sil["buzzer_mode"] == "SILENCED"

    # 2. In hardware mode, buzzer voice & API commands drive Laptop Speaker without ESP32 GPIO25 writes
    esp_writes: list[bytes] = []

    class FakeESP32:
        is_open = True
        in_waiting = 0

        def write(self, data: bytes) -> None:
            esp_writes.append(data)

        def flush(self) -> None:
            pass

    settings = Settings(
        SMARTROOM_MODE="hardware",
        HARDWARE_TRANSPORT="serial",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "p14_laptop_hw.db"),
    )
    app = create_app(settings)
    bridge = app.state.controller.serial_bridge
    bridge._try_connect_ports = lambda now: None
    bridge._esp_ser = FakeESP32()
    bridge.esp32_connected = True
    bridge.esp32_port = "COM4"
    bridge.esp32_last_rx_ts = 1e12
    bridge.latest_esp32 = {"dht_ok": True, "temp_c": 28.0, "hum_pct": 50.0, "pir": 0, "led_on": False}

    hw_beeps: list[tuple[int, int]] = []
    app.state.controller.laptop_buzzer._beep_fn = lambda f, d: hw_beeps.append((f, d))  # type: ignore[method-assign]

    with TestClient(app) as client:
        on_res = client.post("/api/voice/command", json={"text": "Jarvis, turn on the buzzer"})
        assert on_res.status_code == 200
        assert on_res.json()["state"]["buzzer_on"] is True
        assert "ESP32 D5" in on_res.json()["state"]["buzzer_output_device"]
        assert "esp32 d5" in on_res.json()["reply"].lower()
        assert b"D5_ON\n" in esp_writes

        sil_res = client.post("/api/voice/command", json={"text": "Jarvis, silence the alarm"})
        assert sil_res.status_code == 200
        assert sil_res.json()["state"]["buzzer_on"] is False
        assert sil_res.json()["state"]["buzzer_silenced"] is True
        assert "silenced" in sil_res.json()["reply"].lower()
        assert b"D5_SILENCE\n" in esp_writes

        esp_writes.clear()
        t_res = client.post("/api/voice/command", json={"text": "Jarvis, test the buzzer"})
        assert t_res.status_code == 200
        assert t_res.json()["state"]["buzzer_mode"] == "BEEP3"
        assert esp_writes == [b"D5_BEEP3\n"]
        # Laptop speaker must NOT play in hardware mode
        assert hw_beeps == []
        time.sleep(0.95)
        assert hw_beeps == []

        off_res = client.post("/api/voice/command", json={"text": "Jarvis, turn off the buzzer"})
        assert off_res.status_code == 200
        assert off_res.json()["state"]["buzzer_on"] is False
        assert off_res.json()["state"]["buzzer_mode"] == "OFF"

        # Existing GPIO25 lock safety stays untouched -> zero BUZZER_* writes emitted
        assert not any(b"BUZZER" in w for w in esp_writes)

        html = client.get("/").text
        assert "Laptop Speaker" in html
        for elem in ("ctrl-buzzer-btn", "ctrl-buzzer-on-btn", "ctrl-buzzer-off-btn", "ctrl-buzzer-test-btn", "buzzer-speaker-visual", "card-buzzer-control"):
            assert elem in html


def test_simulation_mq135_relative_alert_and_silence_button(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "p13_sim.db"),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        spike = client.post("/api/simulation/trigger", json={"event": "gas_spike"})
        assert spike.status_code == 200
        assert spike.json()["state"]["buzzer_on"] is True

        # Clicking Silence Buzzer stops active buzzer and suppresses immediate re-trigger on next step
        sil = client.post("/api/devices/buzzer_silence", json={"state": False})
        assert sil.status_code == 200
        assert sil.json()["buzzer_on"] is False
        assert sil.json()["buzzer_silenced"] is True


def test_phase14_independent_buzzer_card_layout(tmp_path: Path):
    sim_settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "p14_cards.db"),
    )
    app = create_app(sim_settings)
    with TestClient(app) as client:
        html = client.get("/").text
        for card_id in ("card-fan-control", "card-light-control", "card-buzzer-control", "card-operating-mode"):
            assert card_id in html
        assert "Laptop Speaker" in html
        assert "buzzer-speaker-visual" in html
        op_card = html.split('id="card-operating-mode"', 1)[1].split("</article>", 1)[0]
        assert "ctrl-buzzer-btn" not in op_card
        assert "buzzer" not in op_card.lower()

