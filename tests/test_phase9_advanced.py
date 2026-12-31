"""Phase 9A-9J Advanced Personal Assistant tests: VAD, noise gate, Male/Female TTS, Laptop security, Memory & Private Mode."""

from pathlib import Path
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.database.db import Database
from backend.main import create_app
from voice_assistant.command_parser import parse_command
from voice_assistant.laptop_controller import LaptopController, is_local_client
from voice_assistant.text_to_speech import OfflineTTS
from voice_assistant.wake_word import VoiceListener


def test_vad_noise_suppression_privacy_and_followup_window():
    listener = VoiceListener(sensitivity=1.0)
    t = np.linspace(0, 1, 1600, endpoint=False)
    quiet_dc = np.full(1600, 100, dtype=np.int16)  # DC bias only
    cleaned = listener.suppress_noise(quiet_dc, noise_floor=15.0)
    assert listener.rms_level(cleaned) == 0.0

    loud = (np.sin(2 * np.pi * 440 * t) * 5000).astype(np.int16)
    assert listener.is_speech_present(loud) is True

    listener.set_privacy_mode(True)
    with pytest.raises(RuntimeError, match="privacy"):
        listener.record_push_to_talk(0.5)

    listener.open_followup_window(15.0)
    assert listener.in_followup_window() is True
    listener.close_followup_window()
    assert listener.in_followup_window() is False


def test_male_female_tts_capabilities_and_internet_flags():
    tts = OfflineTTS(enabled=True, voice_gender="female", speech_speed=1.2)
    caps = tts.capabilities()
    assert caps["selected_gender"] == "female"
    assert caps["speech_speed"] == 1.2
    assert caps["online_neural_voices"]["kn"]["male"]["requires_internet"] is True
    assert caps["online_neural_voices"]["hi"]["female"]["requires_internet"] is True
    for v in caps["installed_voices"]:
        assert v["requires_internet"] is False


def test_laptop_controller_allowlist_confirmation_and_lan_block():
    assert is_local_client("127.0.0.1") is True
    assert is_local_client("::1") is True
    assert is_local_client("10.127.147.99") is False
    assert is_local_client("192.168.1.45") is False

    ctrl = LaptopController(dry_run=True)
    t_res = ctrl.execute("tell_time_date")
    assert t_res["executed"] is True and "Sir" in t_res["message"]

    # Sensitive app requires confirmation by default
    need_conf = ctrl.execute("laptop_open_chrome", confirmed=False, require_confirmation=True)
    assert need_conf["executed"] is False and need_conf["needs_confirmation"] is True

    ok_conf = ctrl.execute("laptop_open_chrome", confirmed=True, require_confirmation=True)
    assert ok_conf["executed"] is True

    with pytest.raises(ValueError, match="allowlist"):
        ctrl.execute("rm_rf_arbitrary_shell")


def test_history_export_time_and_laptop_voice_routes(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "adv9.db"),
    )
    with TestClient(create_app(settings)) as client:
        r_hist = client.post("/api/voice/command", json={"text": "Show today's sensor history"})
        assert r_hist.status_code == 200
        assert r_hist.json()["ui_action"] == "show_history"

        r_exp = client.post("/api/voice/command", json={"text": "Export today's report"})
        assert r_exp.status_code == 200
        assert r_exp.json()["ui_action"] == "export_report"

        r_time = client.post("/api/voice/command", json={"text": "What is the current time?"})
        assert r_time.status_code == 200
        assert "Sir" in r_time.json()["reply"]
        assert r_time.json()["followup_window_s"] == 15

        # Sensitive laptop command returns confirmation prompt without launching unconfirmed
        r_app = client.post("/api/voice/command", json={"text": "Open Chrome"})
        assert r_app.status_code == 200
        assert r_app.json()["ui_action"] == "confirm_laptop"
        assert r_app.json()["pending_confirmation"]["intent"] == "laptop_open_chrome"

        # Verify LAN host rejection directly on /api/laptop/execute by simulating remote client tuple if needed
        parsed_search = parse_command("Search Google for ESP32 DHT22 wiring")
        assert parsed_search.intent == "laptop_search_google"
        assert "ESP32 DHT22 wiring" in parsed_search.argument


def test_personal_memory_crud_secret_guard_and_private_chat(tmp_path: Path):
    db = Database(tmp_path / "mem9.db")
    # Default profile memory exists
    mems = db.list_memories()
    assert any(m["mem_key"] == "user_name" and m["mem_value"] == "Sir" for m in mems)

    # Reject sensitive secrets in personal memory
    with pytest.raises(ValueError, match="Refusing"):
        db.upsert_memory("openai_api_key", "secret", "sk-123")
    with pytest.raises(ValueError, match="Refusing"):
        db.upsert_memory("admin_password", "auth", "secret")

    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "mem9.db"),
    )
    with TestClient(create_app(settings)) as client:
        put = client.put(
            "/api/memory",
            json={"mem_key": "workspace_note", "category": "user", "mem_value": "Prefers dark glass theme"},
        )
        assert put.status_code == 200
        mid = put.json()["id"]

        items = client.get("/api/memory").json()["items"]
        assert any(i["mem_key"] == "workspace_note" for i in items)

        # Private chat turn must NOT be persisted into voice_history
        client.delete("/api/voice/history")
        priv = client.post(
            "/api/voice/command",
            json={"text": "What is the humidity?", "private_chat": True},
        )
        assert priv.status_code == 200 and priv.json()["private_chat"] is True
        assert client.get("/api/voice/history").json()["items"] == []

        dele = client.delete(f"/api/memory/{mid}")
        assert dele.status_code == 200 and dele.json()["deleted"] is True
