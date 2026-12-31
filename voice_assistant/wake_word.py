"""Hybrid Voice Activation: Noise suppression, VAD, Push-to-Talk, Echo Guard, and Wake-Word listener."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import numpy as np
import sounddevice as sd


class VoiceListener:
    """
    Captures microphone audio via sounddevice with mutual-exclusion lock,
    DC-offset/pre-emphasis noise suppression, dynamic VAD, sensitivity scaling,
    15-second follow-up conversation window, and TTS echo prevention.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        muted: bool = False,
        privacy_mode: bool = False,
        sensitivity: float = 1.0,
    ) -> None:
        self.sample_rate = sample_rate
        self.muted = muted
        self.privacy_mode = privacy_mode
        self.sensitivity = max(0.2, min(3.0, float(sensitivity)))
        self.noise_floor_rms: float = 18.0
        self.followup_until: float = 0.0
        self._mic_lock = threading.Lock()
        self.is_listening: bool = False

    def set_muted(self, muted: bool) -> None:
        self.muted = bool(muted)

    def set_privacy_mode(self, enabled: bool) -> None:
        self.privacy_mode = bool(enabled)

    def set_sensitivity(self, sensitivity: float) -> None:
        self.sensitivity = max(0.2, min(3.0, float(sensitivity)))

    def open_followup_window(self, seconds: float = 15.0) -> float:
        self.followup_until = time.monotonic() + max(0.0, float(seconds))
        return self.followup_until

    def in_followup_window(self) -> bool:
        return time.monotonic() < self.followup_until

    def close_followup_window(self) -> None:
        self.followup_until = 0.0

    @staticmethod
    def list_input_devices() -> list[dict[str, Any]]:
        devices = []
        for idx, d in enumerate(sd.query_devices()):
            if int(d.get("max_input_channels", 0)) > 0:
                devices.append(
                    {
                        "index": idx,
                        "name": str(d.get("name", "")),
                        "channels": int(d.get("max_input_channels", 0)),
                        "sample_rate": float(d.get("default_samplerate", 16000.0)),
                    }
                )
        return devices

    @staticmethod
    def suppress_noise(samples: np.ndarray, noise_floor: float = 15.0) -> np.ndarray:
        """Apply lightweight CPU DC-offset removal and soft noise gate."""
        if samples.size == 0:
            return samples
        f = samples.astype(np.float32)
        f = f - np.mean(f)  # Remove DC bias
        gate = max(5.0, noise_floor * 1.15)
        mag = np.abs(f)
        f = np.where(mag < gate, f * 0.25, f)
        return np.clip(f, -32768.0, 32767.0).astype(np.int16)

    @staticmethod
    def rms_level(samples: np.ndarray) -> float:
        if samples.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(samples.astype(np.float32) ** 2)))

    def is_speech_present(self, samples: np.ndarray) -> bool:
        """Voice Activity Detection using calibrated noise floor & user sensitivity."""
        if samples.size == 0:
            return False
        rms = self.rms_level(samples)
        threshold = max(12.0, (self.noise_floor_rms * 2.2) / self.sensitivity)
        return rms >= threshold

    def calibrate_noise_floor(self, duration_seconds: float = 0.4) -> float:
        samples = self.record_push_to_talk(duration_seconds)
        rms = self.rms_level(samples)
        self.noise_floor_rms = max(8.0, min(500.0, rms if rms > 0 else 15.0))
        return round(self.noise_floor_rms, 2)

    def record_push_to_talk(
        self,
        duration_seconds: float = 4.0,
        busy_check: Callable[[], bool] | None = None,
        apply_noise_suppression: bool = True,
    ) -> np.ndarray:
        if self.muted or self.privacy_mode:
            raise RuntimeError("Microphone is muted or in privacy mode.")
        if busy_check and busy_check():
            raise RuntimeError("Ignored microphone trigger while JARVIS is speaking (echo guard).")
        if not self._mic_lock.acquire(blocking=False):
            raise RuntimeError("Microphone capture already active.")
        self.is_listening = True
        try:
            frames = int(self.sample_rate * max(0.3, min(duration_seconds, 12.0)))
            audio = sd.rec(frames, samplerate=self.sample_rate, channels=1, dtype="int16")
            sd.wait()
            flat = audio.flatten()
            if apply_noise_suppression:
                return self.suppress_noise(flat, self.noise_floor_rms)
            return flat
        finally:
            self.is_listening = False
            self._mic_lock.release()

    @staticmethod
    def waveform_bins(samples: np.ndarray, bins: int = 24) -> list[float]:
        if samples.size == 0 or bins <= 0:
            return [0.0] * max(1, bins)
        chunks = np.array_split(np.abs(samples.astype(np.float32)), bins)
        vals = [min(1.0, float(np.mean(c)) / 8000.0) if c.size else 0.0 for c in chunks]
        return [round(v, 3) for v in vals]

    def detect_wake_phrase(
        self,
        transcript: str,
        wake_word: str = "hey jarvis",
        on_wake: Callable[[str], Any] | None = None,
    ) -> bool:
        low = transcript.lower().strip()
        matched = (
            wake_word.lower() in low
            or "hey jarvis" in low
            or "hello jarvis" in low
            or "activate jarvis" in low
            or "jarvis" in low
            or "ಹೇ ಜಾರ್ವಿಸ್" in low
            or "ಜಾರ್ವಿಸ್" in low
            or "हे जार्विस" in low
            or "जार्विस" in low
            or "hey nova" in low
        )
        if matched and on_wake:
            on_wake(transcript)
        return matched


class OpenWakeWordDetector:
    """Offline 'Hey JARVIS' wake-word engine powered by dscripka/openWakeWord (ONNX CPU)."""

    def __init__(self, threshold: float = 0.5) -> None:
        self.threshold = float(threshold)
        self._model: Any = None
        self.load_error: str | None = None

    def ensure_loaded(self) -> bool:
        if self._model is not None:
            return True
        try:
            from openwakeword.model import Model as OWWModel

            self._model = OWWModel(wakeword_models=["hey_jarvis"], inference_framework="onnx")
            self.load_error = None
            return True
        except Exception as exc:
            self.load_error = str(exc)
            return False

    def score_frame(self, pcm_int16: np.ndarray) -> float:
        if pcm_int16.size == 0 or not self.ensure_loaded():
            return 0.0
        scores = self._model.predict(pcm_int16.astype(np.int16))
        return float(max(scores.values())) if scores else 0.0

    def detect_frame(self, pcm_int16: np.ndarray) -> bool:
        return self.score_frame(pcm_int16) >= self.threshold

    def status(self) -> dict[str, Any]:
        loaded = self.ensure_loaded()
        return {
            "engine": "openwakeword",
            "model": "hey_jarvis_v0.1.onnx",
            "loaded": loaded,
            "threshold": self.threshold,
            "error": self.load_error,
        }
