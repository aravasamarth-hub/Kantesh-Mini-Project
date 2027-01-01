"""Application configuration loaded safely from environment / .env."""

import os
from pathlib import Path
from typing import Any, Literal
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def __init__(self, **values: Any) -> None:
        if "_env_file" not in values and os.environ.get("PYTEST_CURRENT_TEST"):
            values["_env_file"] = None
        super().__init__(**values)

    smartroom_mode: Literal["simulation", "hardware"] = Field(
        default="simulation", alias="SMARTROOM_MODE"
    )
    host: str = Field(default="0.0.0.0", alias="HOST")
    port: int = Field(default=8000, alias="PORT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # Local Authentication
    auth_enabled: bool = Field(default=True, alias="SMARTROOM_AUTH_ENABLED")
    admin_username: str = Field(default="admin", alias="SMARTROOM_ADMIN_USERNAME")
    admin_password: str = Field(
        default="change-me-local-pin-or-password", alias="SMARTROOM_ADMIN_PASSWORD"
    )
    secret_key: str = Field(
        default="dev-local-only-replace-me-in-env", alias="SMARTROOM_SECRET_KEY"
    )
    esp32_api_token: str = Field(default="", alias="ESP32_API_TOKEN")

    # ESP32 & UNO Serial Bridge Settings (Phase 8)
    hardware_transport: Literal["serial", "http"] = Field(
        default="serial", alias="HARDWARE_TRANSPORT"
    )
    esp32_base_url: str = Field(default="http://192.168.1.50", alias="ESP32_BASE_URL")
    esp32_poll_interval_seconds: float = Field(
        default=2.0, alias="ESP32_POLL_INTERVAL_SECONDS"
    )
    esp32_timeout_seconds: float = Field(default=3.0, alias="ESP32_TIMEOUT_SECONDS")
    esp32_serial_port: str = Field(default="", alias="ESP32_SERIAL_PORT")
    esp32_baud_rate: int = Field(default=115200, alias="ESP32_BAUD_RATE")
    esp32_usb_vid: int = Field(default=0x10C4, alias="ESP32_USB_VID")
    esp32_usb_pid: int = Field(default=0xEA60, alias="ESP32_USB_PID")
    uno_relay_serial_port: str = Field(default="", alias="UNO_RELAY_SERIAL_PORT")
    uno_relay_baud_rate: int = Field(default=115200, alias="UNO_RELAY_BAUD_RATE")
    uno_relay_usb_vid: int = Field(default=0x0403, alias="UNO_RELAY_USB_VID")
    uno_relay_usb_pid: int = Field(default=0x6001, alias="UNO_RELAY_USB_PID")
    uno_allow_ch340_unified: bool = Field(default=True, alias="UNO_ALLOW_CH340_UNIFIED")
    relay_dry_test_only: bool = Field(default=True, alias="RELAY_DRY_TEST_ONLY")
    allow_relay_activation: bool = Field(default=False, alias="ALLOW_RELAY_ACTIVATION")
    allow_buzzer_activation: bool = Field(default=False, alias="ALLOW_BUZZER_ACTIVATION")
    fan_emergency_only: bool = Field(default=True, alias="FAN_EMERGENCY_ONLY")

    # Database
    database_path: str = Field(default="data/smartroom.db", alias="DATABASE_PATH")

    # Voice Assistant (JARVIS AI, backwards-compatible with NOVA_* env keys)
    nova_stt_engine: str = Field(
        default="vosk",
        validation_alias=AliasChoices("JARVIS_STT_ENGINE", "NOVA_STT_ENGINE"),
    )
    nova_language: str = Field(
        default="en",
        validation_alias=AliasChoices("JARVIS_LANGUAGE", "NOVA_LANGUAGE"),
    )
    nova_wake_word: str = Field(
        default="hey jarvis",
        validation_alias=AliasChoices("JARVIS_WAKE_WORD", "NOVA_WAKE_WORD"),
    )
    nova_wake_word_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("JARVIS_WAKE_WORD_ENABLED", "NOVA_WAKE_WORD_ENABLED"),
    )
    nova_mic_muted: bool = Field(
        default=False,
        validation_alias=AliasChoices("JARVIS_MIC_MUTED", "NOVA_MIC_MUTED"),
    )
    nova_tts_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("JARVIS_TTS_ENABLED", "NOVA_TTS_ENABLED"),
    )
    nova_vosk_model_en: str = Field(
        default="models/vosk-model-small-en-in-0.4",
        validation_alias=AliasChoices("JARVIS_VOSK_MODEL_EN", "NOVA_VOSK_MODEL_EN"),
    )
    nova_vosk_model_hi: str = Field(
        default="models/vosk-model-small-hi-0.22",
        validation_alias=AliasChoices("JARVIS_VOSK_MODEL_HI", "NOVA_VOSK_MODEL_HI"),
    )
    nova_address_user: str = Field(
        default="Sir",
        validation_alias=AliasChoices("JARVIS_ADDRESS_USER", "NOVA_ADDRESS_USER"),
    )
    nova_tts_voice_gender: str = Field(
        default="male",
        validation_alias=AliasChoices("JARVIS_TTS_VOICE_GENDER", "NOVA_TTS_VOICE_GENDER"),
    )
    nova_tts_rate: int = Field(
        default=170,
        validation_alias=AliasChoices("JARVIS_TTS_RATE", "NOVA_TTS_RATE"),
    )
    nova_tts_volume: float = Field(
        default=0.9,
        validation_alias=AliasChoices("JARVIS_TTS_VOLUME", "NOVA_TTS_VOLUME"),
    )
    nova_online_tts_opt_in: bool = Field(
        default=True,
        validation_alias=AliasChoices("JARVIS_ONLINE_TTS_OPT_IN", "NOVA_ONLINE_TTS_OPT_IN"),
    )
    nova_online_stt_opt_in: bool = Field(
        default=False,
        validation_alias=AliasChoices("JARVIS_ONLINE_STT_OPT_IN", "NOVA_ONLINE_STT_OPT_IN"),
    )
    jarvis_session_seconds: int = Field(
        default=600,
        validation_alias=AliasChoices("JARVIS_SESSION_SECONDS"),
    )

    # Optional Hybrid Local / Online General AI (never directly executes hardware or shell)
    ai_mode: Literal[
        "auto", "online", "offline", "hybrid",
        "auto_local", "ollama_local", "offline_only", "online_api"
    ] = Field(default="hybrid", alias="AI_MODE")
    ai_preferred_provider: str = Field(default="gemini", alias="AI_PREFERRED_PROVIDER")
    ai_fallback_enabled: bool = Field(default=True, alias="AI_FALLBACK_ENABLED")
    ai_allow_paid_fallback: bool = Field(default=False, alias="AI_ALLOW_PAID_FALLBACK")
    ai_provider: str = Field(default="gemini", alias="AI_PROVIDER")

    ollama_base_url: str = Field(
        default="http://127.0.0.1:11434", alias="OLLAMA_BASE_URL"
    )
    ollama_model: str = Field(default="llama3.2:1b", alias="OLLAMA_MODEL")

    # Telegram Smartphone Notifications & Multi-Location Reporting
    telegram_bot_token: str = Field(default="", alias="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str = Field(default="", alias="TELEGRAM_CHAT_ID")
    telegram_enabled: bool = Field(default=False, alias="TELEGRAM_ENABLED")
    report_interval_seconds: int = Field(default=300, alias="REPORT_INTERVAL_SECONDS")
    emergency_alerts_enabled: bool = Field(default=True, alias="EMERGENCY_ALERTS_ENABLED")
    emergency_repeat_seconds: int = Field(default=60, alias="EMERGENCY_REPEAT_SECONDS")
    report_timezone: str = Field(default="Asia/Kolkata", alias="REPORT_TIMEZONE")
    location_id: str = Field(default="room_1", alias="LOCATION_ID")
    location_label: str = Field(default="Room 1 (Kantesh SmartRoom)", alias="LOCATION_LABEL")
    critical_temp_c: float = Field(default=38.0, alias="CRITICAL_TEMP_C")
    mq2_alert_pct: float = Field(default=45.0, alias="MQ2_ALERT_PCT")

    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")

    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    groq_base_url: str = Field(
        default="https://api.groq.com/openai/v1", alias="GROQ_BASE_URL"
    )
    groq_model: str = Field(default="openai/gpt-oss-120b", alias="GROQ_MODEL")

    openrouter_api_key: str = Field(default="", alias="OPENROUTER_API_KEY")
    openrouter_base_url: str = Field(
        default="https://openrouter.ai/api/v1", alias="OPENROUTER_BASE_URL"
    )
    openrouter_model: str = Field(default="openrouter/free", alias="OPENROUTER_MODEL")

    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_base_url: str = Field(
        default="https://api.openai.com/v1", alias="OPENAI_BASE_URL"
    )
    openai_model: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL")

    env_file_override: str = Field(default="", alias="SMARTROOM_ENV_FILE")

    @property
    def resolved_env_path(self) -> Path:
        if self.env_file_override:
            p = Path(self.env_file_override)
            return p if p.is_absolute() else PROJECT_ROOT / p
        return PROJECT_ROOT / ".env"

    @property
    def resolved_db_path(self) -> Path:
        p = Path(self.database_path)
        return p if p.is_absolute() else PROJECT_ROOT / p


def get_settings() -> Settings:
    return Settings()
