"""Offline Speech-to-Text engine (Vosk lightweight CPU) for 8 GB RAM systems."""

from __future__ import annotations

import io
import json
import threading
import wave
from pathlib import Path
from typing import Any


class OfflineSTT:
    """
    Evaluates local Vosk models per language and runs CPU-lightweight offline transcription.
    Caches at most ONE loaded Vosk model in memory at a time to respect 8 GB RAM budgets.
    Reports missing or unsupported offline models explicitly instead of faking support.
    """

    def __init__(self, model_paths: dict[str, Path]) -> None:
        self.model_paths = model_paths
        self._lock = threading.Lock()
        self._loaded_lang: str | None = None
        self._loaded_model: Any = None

    def status(self) -> dict[str, Any]:
        available: dict[str, str] = {}
        missing: dict[str, str] = {}
        for lang, path in self.model_paths.items():
            if path.exists() and any(path.iterdir()):
                available[lang] = str(path)
            else:
                missing[lang] = str(path)
        return {
            "engine": "vosk",
            "available_languages": list(available.keys()),
            "missing_models": missing,
            "kannada_note": (
                "Offline Vosk small models support English and Hindi; "
                "Kannada speech recognition uses browser Web Speech (kn-IN) when online or text/multilingual input."
            ),
        }

    def _get_model(self, lang: str) -> Any:
        from vosk import Model, SetLogLevel

        SetLogLevel(-1)
        path = self.model_paths.get(lang)
        if not path or not path.exists() or not any(path.iterdir()):
            raise FileNotFoundError(
                f"Offline Vosk model for '{lang}' is not installed at {path}."
            )
        if self._loaded_lang != lang or self._loaded_model is None:
            # Release previous model before loading the new one to keep RAM low
            self._loaded_model = None
            self._loaded_lang = lang
            self._loaded_model = Model(str(path))
        return self._loaded_model

    def transcribe_pcm16(
        self, pcm_bytes: bytes, language: str = "en", sample_rate: int = 16000
    ) -> dict[str, Any]:
        if language == "kn" and "kn" not in self.model_paths:
            return {
                "ok": False,
                "text": "",
                "engine": "vosk",
                "language": language,
                "error": "No offline Kannada Vosk model exists; use browser STT (kn-IN) or English/Hindi offline STT.",
            }
        target_lang = language if language in self.model_paths else "en"
        try:
            from vosk import KaldiRecognizer

            with self._lock:
                model = self._get_model(target_lang)
                rec = KaldiRecognizer(model, sample_rate)
                rec.AcceptWaveform(pcm_bytes)
                res = json.loads(rec.FinalResult())
                text = str(res.get("text", "")).strip()
            return {
                "ok": True,
                "text": text,
                "engine": "vosk",
                "language": target_lang,
                "error": None,
            }
        except Exception as exc:
            return {
                "ok": False,
                "text": "",
                "engine": "vosk",
                "language": target_lang,
                "error": str(exc),
            }

    def transcribe_wav_bytes(self, wav_bytes: bytes, language: str = "en") -> dict[str, Any]:
        try:
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                sample_rate = wf.getframerate()
                raw = wf.readframes(wf.getnframes())
            if sampwidth != 2:
                return {"ok": False, "text": "", "error": "Expected 16-bit PCM WAV audio."}
            if channels > 1:
                import numpy as np

                arr = np.frombuffer(raw, dtype=np.int16).reshape(-1, channels)
                raw = arr[:, 0].astype(np.int16).tobytes()
            return self.transcribe_pcm16(raw, language=language, sample_rate=sample_rate)
        except Exception as exc:
            return {"ok": False, "text": "", "error": f"Invalid WAV audio: {exc}"}
