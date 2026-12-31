"""Modular speech recognition interface (Phase 3 alias around Vosk OfflineSTT)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from voice_assistant.speech_to_text import OfflineSTT


class JarvisSpeechRecognizer(OfflineSTT):
    """Lightweight offline recognizer supporting Indian English, US English, and Hindi."""

    def __init__(self, model_paths: dict[str, Path]) -> None:
        super().__init__(model_paths)

    def supported_summary(self) -> dict[str, Any]:
        return self.status()


__all__ = ["JarvisSpeechRecognizer", "OfflineSTT"]
