"""Modular speech output interface (Phase 3 alias around Windows SAPI5 + Edge TTS)."""

from voice_assistant.text_to_speech import NEURAL_VOICES, OfflineTTS

__all__ = ["OfflineTTS", "NEURAL_VOICES"]
