"""Phase 12 Tests: Sub-300ms Local Voice Routing, Non-Blocking AI Status, CH340 Handshake, UI Simplification & Circuit Assets."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.database.db import Database
from backend.main import create_app
from backend.services.room_controller import RoomController
from backend.services.serial_bridge import SerialBridge, identify_serial_ports
from voice_assistant.ai_engine import AIEngine, ProviderCallError
from voice_assistant.command_parser import parse_command
from voice_assistant.session_manager import JarvisSessionManager


def test_offline_no_keys_status_is_fast_and_clarifies_incomplete_query(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "p12_fast.db"),
        GEMINI_API_KEY="",
        OPENAI_API_KEY="",
        GROQ_API_KEY="",
        OPENROUTER_API_KEY="",
        JARVIS_AI_MODE="hybrid",
        JARVIS_AI_TIMEOUT_SECONDS=2.0,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        t0 = time.perf_counter()
        st = client.get("/api/ai/status")
        status_ms = (time.perf_counter() - t0) * 1000.0
        assert st.status_code == 200
        assert status_ms < 250.0, f"/api/ai/status should be instant cached, took {status_ms:.1f}ms"

        # Local hardware/sensor command with wake prefix in same utterance
        t1 = time.perf_counter()
        cmd_res = client.post(
            "/api/voice/command",
            json={"text": "Hey Jarvis, turn on the light", "source": "test"},
        )
        cmd_ms = (time.perf_counter() - t1) * 1000.0
        assert cmd_res.status_code == 200
        body = cmd_res.json()
        assert body["intent"] == "light_on"
        assert body["state"]["light_on"] is True
        assert body["timings_ms"]["total_ms"] < 300.0
        assert cmd_ms < 300.0

        # Incomplete query stub must clarify quickly with 0 external AI wait
        t2 = time.perf_counter()
        inc_res = client.post(
            "/api/voice/command",
            json={"text": "tell me my current", "source": "test"},
        )
        inc_ms = (time.perf_counter() - t2) * 1000.0
        assert inc_res.status_code == 200
        inc_body = inc_res.json()
        assert inc_body["intent"] == "clarify_request"
        assert inc_body["provider"] == "deterministic_local"
        assert inc_ms < 250.0
        assert "127.0.0.1" not in inc_body["reply"]
        assert "Ollama" not in inc_body["reply"]


def test_slow_provider_fallback_and_local_command_speed(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "p12_ai.db"),
        GEMINI_API_KEY="AIzaSyFakeTestKeyForMockOnly123456",
        JARVIS_AI_MODE="hybrid",
        JARVIS_AI_TIMEOUT_SECONDS=1.5,
    )
    engine = AIEngine(settings)
    # Mark Ollama already checked offline so cached status avoids local socket waits
    engine._ollama_cache["ready"] = False
    engine._ollama_cache["checked_at"] = time.monotonic()
    engine._ollama_cache["backoff_until"] = time.monotonic() + 60.0

    async def fake_slow_gemini(*args, **kwargs):
        raise ProviderCallError("gemini", "timeout", "simulated timeout")

    async def run():
        with patch.object(engine, "_call_single_provider", side_effect=fake_slow_gemini):
            result = await engine.generate_chat(
                prompt="Explain orbital mechanics briefly.",
                room_summary="Mode=simulation, Temp=25C",
                language="en",
            )
            assert result.fallback_used is True
            assert result.provider == "deterministic_offline"
            assert "127.0.0.1" not in result.text
            assert "daemon" not in result.text.lower()

    asyncio.run(run())


def test_session_followup_timeout_and_stop_speaking_interruption(tmp_path: Path):
    now = [100.0]
    mgr = JarvisSessionManager(duration_seconds=600.0, clock=lambda: now[0])
    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "p12_sess.db"),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # Activate via command + follow-up command without repeating wake word
        r1 = client.post("/api/voice/command", json={"text": "Hey Jarvis, what is the room temperature?"})
        assert r1.status_code == 200
        assert r1.json()["intent"] == "query_temperature"

        r2 = client.post("/api/voice/command", json={"text": "Stop speaking"})
        assert r2.status_code == 200
        assert r2.json()["intent"] == "stop_speaking"
        assert r2.json()["ui_action"] == "stop_speaking"

    mgr.activate()
    assert mgr.is_active() is True
    now[0] += 600.0
    assert mgr.check_timeout() == "Sir, I am entering standby mode."
    assert mgr.is_active() is False


def test_ch340_noisy_handshake_retry_and_usb_disconnect_lock_safety(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="hardware",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "p12_hw.db"),
        UNO_ALLOW_CH340_UNIFIED=True,
    )
    bridge = SerialBridge(settings)
    bridge._lock_path = tmp_path / "bridge.lock"

    class FakeCH340Serial:
        def __init__(self, port, baudrate, timeout=0.35):
            self.port = port
            self.is_open = True
            self.writes = []
            self._reads = [
                b"",  # 1st read after flush returns empty before UNO boot settles
                b"booting...\r\n",  # noise
                b"[STATUS] Relay=OFF Contact=NO_D2_FEEDBACK Feedback=COMMANDED_ONLY UptimeMs=2100\r\n",
            ]

        def reset_input_buffer(self):
            pass

        def write(self, data):
            self.writes.append(data)

        def flush(self):
            pass

        def readline(self):
            if self._reads:
                return self._reads.pop(0)
            return b""

        def close(self):
            self.is_open = False

    fake_ports = [
        SimpleNamespace(
            device="COM3",
            vid=0x1A86,
            pid=0x7523,
            description="USB-SERIAL CH340 (COM3)",
            hwid="USB VID:PID=1A86:7523",
        )
    ]

    with (
        patch("serial.tools.list_ports.comports", return_value=fake_ports),
        patch("serial.Serial", side_effect=FakeCH340Serial),
        patch("time.sleep", return_value=None),
    ):
        detected = identify_serial_ports(settings)
        assert detected.uno_port == "COM3"
        assert detected.uno_is_ch340 is True

        bridge._try_connect_ports(now=100.0)
        assert bridge.uno_connected is True
        assert bridge.uno_port == "COM3"
        assert bridge.relay_feedback_mode == "COMMANDED_ONLY"
        assert bridge.actuator_locked is True  # Safety lock must stay ON by default

    # Lock engaged & USB disconnected behavior in RoomController
    db = Database(settings.resolved_db_path)
    ctrl = RoomController(settings, db)
    ctrl.serial_bridge = bridge
    assert ctrl.get_public_state()["actuator_locked"] is True

    async def check_safety():
        try:
            await ctrl.set_device("fan", True, actor="test")
            raise AssertionError("Fan must not activate while safety lock is active")
        except ValueError as exc:
            assert "safety lock" in str(exc).lower()

        bridge._close_uno_safe()
        assert bridge.uno_connected is False
        assert ctrl.get_public_state()["uno_connected"] is False

    asyncio.run(check_safety())


def test_simplified_ui_and_circuit_assets_served(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "p12_ui.db"),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        html_res = client.get("/")
        assert html_res.status_code == 200
        html = html_res.text

        # Removed 7 voice buttons & Diagnostics/Settings pages must not appear
        for removed_label in (
            "Activate JARVIS (10m)",
            "Stay Active",
            "Go to Sleep",
            "Browser Mic (PTT)",
            "Offline Mic (Vosk)",
            "Preview Voice",
            "Stop Speaking",
            "8. Diagnostics",
            "9. Settings",
            'data-section="diagnostics"',
            'data-section="settings"',
            "overview-session-pill",
            "asst-followup-pill",
        ):
            assert removed_label not in html, f"Removed UI element still present: {removed_label}"

        # Required Phase 12 elements
        assert "jarvis-session-pill" in html
        assert "8. Circuit Guide" in html
        assert "Suggested breadboard layout. E16 to VIN confirmed. Follow the printed pin labels." in html
        assert "/assets/JARVIS_Circuit.png" in html
        assert "/assets/JARVIS_Circuit.pdf" in html
        assert 'data-state-role="fan-display-on"' in html
        assert 'data-state-role="fan-display-off"' in html
        assert 'data-state-role="fan-auto"' in html

        png_res = client.get("/assets/JARVIS_Circuit.png")
        assert png_res.status_code == 200
        assert len(png_res.content) > 10000

        pdf_res = client.get("/assets/JARVIS_Circuit.pdf")
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF")


def test_uno_active_high_firmware_and_voice_dashboard_fan_mapping(tmp_path: Path):
    from backend.config import PROJECT_ROOT
    from backend.services.serial_bridge import parse_uno_feedback_line

    ino_path = PROJECT_ROOT / "firmware" / "component_tests" / "14_uno_combined_controller" / "14_uno_combined_controller.ino"
    ino_src = ino_path.read_text(encoding="utf-8")

    # Verify active-HIGH polarity preserved (Phase 30 display-only rule) with safe pre-OUTPUT LOW startup & watchdog off
    assert "const bool RELAY_ACTIVE_LOW = false;" in ino_src
    assert "RELAY_ACTIVE_LOW ? LOW  : HIGH" in ino_src
    assert "RELAY_ACTIVE_LOW ? HIGH : LOW" in ino_src
    assert ino_src.index("digitalWrite(PIN_RELAY_IN, RELAY_OFF_LEVEL);") < ino_src.index("pinMode(PIN_RELAY_IN, OUTPUT);")
    assert "setRelaySafe(false);" in ino_src

    # Verify parser handles Polarity=ACTIVE_HIGH feedback lines cleanly
    parsed_on = parse_uno_feedback_line(
        "[ACK] CMD=FAN_ON | Feedback=COMMANDED_ONLY | Commanded=ON | Polarity=ACTIVE_HIGH | D7=HIGH | Contact=NO_D2_FEEDBACK | UptimeMs=101"
    )
    assert parsed_on is not None
    assert parsed_on["Commanded"] == "ON"
    assert parsed_on["Polarity"] == "ACTIVE_HIGH"
    assert parsed_on["D7"] == "HIGH"

    # Verify voice + dashboard + safety lock emit exact FAN_ON / FAN_OFF serial commands when unlocked
    writes: list[bytes] = []

    class FakeSer:
        is_open = True
        in_waiting = 0

        def write(self, data: bytes) -> None:
            writes.append(data)

        def flush(self) -> None:
            pass

    settings = Settings(
        SMARTROOM_MODE="hardware",
        HARDWARE_TRANSPORT="serial",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "p12_fan_sync.db"),
    )
    app = create_app(settings)
    bridge = app.state.controller.serial_bridge
    bridge._try_connect_ports = lambda now: None
    bridge._uno_ser = FakeSer()
    bridge.uno_connected = True
    bridge.uno_port = "COM3"

    with TestClient(app) as client:
        # Locked by default -> turning ON via voice or dashboard is blocked
        blocked = client.post("/api/devices/fan", json={"state": True})
        assert blocked.status_code == 400

        # Unlock after explicit confirmation -> voice & dashboard stay synchronized
        unlock = client.post("/api/safety/actuator-lock", json={"locked": False, "confirm_wiring": True})
        assert unlock.status_code == 200
        assert unlock.json()["actuator_locked"] is False

        v_on = client.post("/api/voice/command", json={"text": "Turn on the fan"})
        assert v_on.status_code == 200
        assert v_on.json()["state"]["fan_on"] is True
        assert v_on.json()["state"]["relay_commanded"] is True
        assert writes[-1] == b"FAN_ON\n"

        d_off = client.post("/api/devices/fan", json={"state": False})
        assert d_off.status_code == 200
        assert d_off.json()["fan_on"] is False
        assert d_off.json()["relay_commanded"] is False
        assert writes[-1] == b"FAN_OFF\n"

        # Engaging safety lock immediately forces FAN_OFF
        d_on = client.post("/api/devices/fan", json={"state": True})
        assert d_on.json()["fan_on"] is True
        assert writes[-1] == b"FAN_ON\n"

        lock_res = client.post("/api/safety/actuator-lock", json={"locked": True})
        assert lock_res.status_code == 200
        assert lock_res.json()["fan_on"] is False
        assert lock_res.json()["relay_commanded"] is False
        assert writes[-1] == b"FAN_OFF\n"

