"""Tests for NOVA AI multilingual allowlisted command parser and honest capability checks."""

from pathlib import Path
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from voice_assistant.command_parser import parse_command
from voice_assistant.wake_word import VoiceListener
import numpy as np


def test_english_commands_with_and_without_wake_word():
    p1 = parse_command("Hey Nova, turn on the fan.")
    assert p1.wake_word_detected is True
    assert p1.intent == "fan_on"
    assert p1.is_hardware_action is True

    p2 = parse_command("Turn off the light.")
    assert p2.intent == "light_off"

    p3 = parse_command("What is the room temperature?")
    assert p3.intent == "query_temperature"
    assert p3.is_hardware_action is False

    p4 = parse_command("Enable automatic mode.")
    assert p4.intent == "auto_enable"

    p5 = parse_command("Turn everything off.")
    assert p5.intent == "all_off"


def test_kannada_and_hindi_commands():
    kn = parse_command("ಯಾರಾದರೂ ರೂಮಿನಲ್ಲಿ ಇದ್ದಾರಾ?")
    assert kn.language == "kn"
    assert kn.intent == "query_motion"

    hi = parse_command("पंखा चालू करो।")
    assert hi.language == "hi"
    assert hi.intent == "fan_on"


def test_voice_capabilities_reports_missing_models_honestly(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "voice_caps.db"),
        NOVA_VOSK_MODEL_EN=str(tmp_path / "missing_en"),
        NOVA_VOSK_MODEL_HI=str(tmp_path / "missing_hi"),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        resp = client.get("/api/voice/capabilities")
        assert resp.status_code == 200
        data = resp.json()
        assert data["stt"]["engine"] == "vosk"
        assert "en" in data["stt"]["missing_models"]
        assert "hi" in data["stt"]["missing_models"]
        assert data["online_ai_configured"] is False


def test_voice_listener_wake_word_and_rms():
    listener = VoiceListener()
    assert listener.detect_wake_phrase("Hey Nova, check temperature") is True
    assert listener.detect_wake_phrase("turn on the fan") is False
    assert listener.rms_level(np.array([0, 0, 0], dtype=np.int16)) == 0.0
    assert listener.rms_level(np.array([100, -100], dtype=np.int16)) == 100.0
