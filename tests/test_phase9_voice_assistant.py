"""Phase 9 tests: Offline Vosk STT, male TTS & echo guard, 'Sir' persona, SQLite prefs, tray lock, and routes."""

import io
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.config import PROJECT_ROOT, Settings
from backend.main import create_app
from voice_assistant.assistant import NovaAssistant
from voice_assistant.command_parser import parse_command
from voice_assistant.text_to_speech import OfflineTTS
from voice_assistant.tray_app import NovaTrayService
from voice_assistant.wake_word import VoiceListener


def _make_silence_wav(duration_s: float = 0.6, sr: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(np.zeros(int(sr * duration_s), dtype=np.int16).tobytes())
    return buf.getvalue()


def test_phase9_command_parser_all_requested_commands():
    assert parse_command("Hey NOVA, turn on the light.").intent == "light_on"
    assert parse_command("Turn off the light.").intent == "light_off"
    assert parse_command("Enable automatic lighting.").intent == "auto_enable"
    assert parse_command("What is the room temperature?").intent == "query_temperature"
    assert parse_command("What is the humidity?").intent == "query_humidity"
    assert parse_command("Is anyone in the room?").intent == "query_motion"
    assert parse_command("Show air sensor readings.").intent == "query_air_quality"
    assert parse_command("Give me a complete room status.").intent == "query_status"
    assert parse_command("Open the dashboard.").intent == "open_dashboard"
    assert parse_command("Stop speaking.").intent == "stop_speaking"


def test_sir_persona_and_safety_wording_offline():
    reply_temp = NovaAssistant.format_sensor_or_action_reply(
        "query_temperature", "en", {"temperature_c": None, "is_simulated": False}, "Sir"
    )
    assert "Sir" in reply_temp and "unavailable" in reply_temp.lower()

    reply_air = NovaAssistant.format_sensor_or_action_reply(
        "query_air_quality", "en", {"gas_raw": 42, "mq_mv": 175, "gas_relative_pct": 1.0}, "Sir"
    )
    assert "Sir" in reply_air and "uncalibrated" in reply_air.lower()

    reply_fan = NovaAssistant.format_sensor_or_action_reply("fan_on", "en", {"uno_connected": False}, "Sir")
    assert "Sir" in reply_fan and "disabled" in reply_fan.lower()


def test_echo_guard_and_single_mic_prevention():
    tts = OfflineTTS(enabled=True)
    tts.is_speaking = True
    assert tts.is_audio_busy() is True

    listener = VoiceListener()
    with pytest.raises(RuntimeError, match="echo guard"):
        listener.record_push_to_talk(1.0, busy_check=tts.is_audio_busy)

    tts.stop()
    assert tts.is_speaking is False


def test_offline_vosk_stt_models_transcribe_cleanly(tmp_path: Path):
    en_dir = PROJECT_ROOT / "models" / "vosk-model-small-en-us-0.15"
    hi_dir = PROJECT_ROOT / "models" / "vosk-model-small-hi-0.22"
    if not en_dir.exists() or not hi_dir.exists():
        pytest.skip("Vosk models not present locally.")

    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "stt_test.db"),
    )
    assistant = NovaAssistant(settings)
    status = assistant.stt.status()
    assert "en" in status["available_languages"]
    assert "hi" in status["available_languages"]

    wav_bytes = _make_silence_wav()
    res_en = assistant.stt.transcribe_wav_bytes(wav_bytes, language="en")
    assert res_en["ok"] is True
    assert res_en["engine"] == "vosk"

    res_kn = assistant.stt.transcribe_wav_bytes(wav_bytes, language="kn")
    assert res_kn["ok"] is False
    assert "Kannada" in res_kn["error"]


def test_preferences_history_clear_transcribe_and_voice_actions(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "phase9_api.db"),
    )
    with TestClient(create_app(settings)) as client:
        # Default preferences (continuous listening defaults OFF / opt-in)
        prefs = client.get("/api/voice/preferences").json()
        assert prefs["continuous_listening"] is False
        assert prefs["address_as"] == "Sir"

        upd = client.put(
            "/api/voice/preferences",
            json={"volume": 0.75, "continuous_listening": True, "ai_mode": "offline_only"},
        )
        assert upd.status_code == 200
        assert upd.json()["volume"] == 0.75
        assert upd.json()["continuous_listening"] is True

        # Command actions + Sir reply
        r_dash = client.post("/api/voice/command", json={"text": "Hey NOVA, open the dashboard"})
        assert r_dash.status_code == 200
        assert r_dash.json()["ui_action"] == "open_dashboard"
        assert "Sir" in r_dash.json()["reply"]

        r_stop = client.post("/api/voice/command", json={"text": "Stop speaking"})
        assert r_stop.status_code == 200
        assert r_stop.json()["ui_action"] == "stop_speaking"

        # Clear conversation history
        hist_before = client.get("/api/voice/history").json()["items"]
        assert len(hist_before) >= 2
        clr = client.delete("/api/voice/history")
        assert clr.status_code == 200 and clr.json()["cleared"] is True
        assert client.get("/api/voice/history").json()["items"] == []

        # WAV transcribe upload endpoint
        up = client.post(
            "/api/voice/transcribe",
            data={"language": "en"},
            files={"audio": ("test.wav", _make_silence_wav(), "audio/wav")},
        )
        assert up.status_code == 200
        assert "engine" in up.json()


def test_tray_single_instance_lock_prevents_duplicates(tmp_path: Path):
    svc1 = NovaTrayService()
    svc2 = NovaTrayService()
    svc1._lock_path = tmp_path / ".test_tray.lock"
    svc2._lock_path = tmp_path / ".test_tray.lock"
    try:
        assert svc1.acquire_single_instance() is True
        assert svc2.acquire_single_instance() is False
    finally:
        svc1.release_single_instance()
    assert svc2.acquire_single_instance() is True
    svc2.release_single_instance()
