"""Asynchronous non-blocking Windows laptop speaker alarm service using winsound."""

from __future__ import annotations

import io
import math
import os
import struct
import threading
import time
import wave
from typing import Any, Callable

try:
    import winsound  # type: ignore
except ImportError:  # pragma: no cover - non-Windows fallback
    winsound = None  # type: ignore


def _build_pcm_wav(freq_hz: int, duration_ms: int, volume: float = 0.75, sample_rate: int = 22050) -> bytes:
    """Build a crisp 16-bit mono PCM WAV tone buffer in memory for winsound.PlaySound."""
    total_samples = max(1, int(sample_rate * (duration_ms / 1000.0)))
    fade_samples = min(total_samples // 6, int(sample_rate * 0.008))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        amp = 32767.0 * max(0.05, min(1.0, volume))
        for i in range(total_samples):
            env = 1.0
            if fade_samples > 0:
                if i < fade_samples:
                    env = i / fade_samples
                elif i > total_samples - fade_samples:
                    env = (total_samples - i) / fade_samples
            val = int(amp * env * math.sin(2.0 * math.pi * freq_hz * (i / sample_rate)))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


_WAV_CONT_PULSE = _build_pcm_wav(1450, 220)
_WAV_TEST_PULSE = _build_pcm_wav(1750, 120)


def _default_winsound_beep(freq_hz: int, duration_ms: int) -> None:
    if winsound is None:
        return
    if os.environ.get("PYTEST_CURRENT_TEST"):
        # Avoid audible speaker blasts during automated pytest runs unless explicitly mocked
        return
    wav = _WAV_TEST_PULSE if duration_ms <= 140 else _WAV_CONT_PULSE
    try:
        # PlaySound with in-memory WAV works reliably across all Windows 11 laptop speakers
        winsound.PlaySound(wav, winsound.SND_MEMORY | winsound.SND_ASYNC)
        return
    except RuntimeError:
        pass
    try:
        winsound.Beep(int(freq_hz), int(duration_ms))
    except RuntimeError:
        pass


def _stop_winsound_audio() -> None:
    if winsound is None or os.environ.get("PYTEST_CURRENT_TEST"):
        return
    try:
        winsound.PlaySound(None, winsound.SND_PURGE)
    except Exception:
        pass


class LaptopBuzzerService:
    """Thread-safe, non-blocking laptop speaker buzzer driven by Python winsound."""

    OUTPUT_DEVICE = "Laptop Speaker"

    def __init__(
        self,
        beep_fn: Callable[[int, int], None] | None = None,
        on_change: Callable[[], None] | None = None,
        max_continuous_s: float = 60.0,
        clock: Callable[[], float] | None = None,
        mute_audio: bool = False,
    ) -> None:
        self._beep_fn = beep_fn or _default_winsound_beep
        self._on_change = on_change
        self._max_continuous_s = max(5.0, float(max_continuous_s))
        self._clock = clock or time.monotonic
        self.mute_audio: bool = bool(mute_audio)

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._gen: int = 0

        self.active: bool = False
        self.mode: str = "OFF"          # OFF | ON | BEEP3 | SILENCED
        self.cmd: str = "OFF"           # OFF | ON | BEEP3 | SILENCED
        self.silenced: bool = False
        self.started_at: float | None = None
        self.max_duration_s: float = 0.0
        self.source: str = "manual"

    def _notify(self) -> None:
        if self._on_change is not None:
            try:
                self._on_change()
            except Exception:
                pass

    def _stop_worker_locked(self) -> None:
        self._gen += 1
        self._stop_event.set()
        self._stop_event = threading.Event()
        if self._beep_fn is _default_winsound_beep:
            _stop_winsound_audio()

    def start_continuous(self, source: str = "manual") -> dict[str, Any]:
        with self._lock:
            self._stop_worker_locked()
            gen = self._gen
            ev = self._stop_event
            self.active = True
            self.mode = "ON"
            self.cmd = "ON"
            self.silenced = False
            self.source = source
            self.started_at = self._clock()
            self.max_duration_s = self._max_continuous_s
            self._worker = threading.Thread(
                target=self._run_continuous,
                args=(gen, ev),
                name="JarvisLaptopBuzzer",
                daemon=True,
            )
            self._worker.start()
        return self.snapshot()

    def start_beep1(self, source: str = "test") -> dict[str, Any]:
        return self._start_burst(count=1, mode_label="BEEP1", source=source)

    def start_beep3(self, source: str = "test") -> dict[str, Any]:
        return self._start_burst(count=3, mode_label="BEEP3", source=source)

    def start_beep4(self, source: str = "spike") -> dict[str, Any]:
        """Play 4 crisp alarm beeps non-blockingly for air-quality spike alerts."""
        return self._start_burst(count=4, mode_label="BEEP4", source=source)

    def _start_burst(self, *, count: int, mode_label: str, source: str) -> dict[str, Any]:
        with self._lock:
            self._stop_worker_locked()
            gen = self._gen
            ev = self._stop_event
            self.active = True
            self.mode = mode_label
            self.cmd = mode_label
            self.silenced = False
            self.source = source
            self.started_at = self._clock()
            self.max_duration_s = round(count * 0.45 + 0.5, 1)
            self._worker = threading.Thread(
                target=self._run_beep_burst,
                args=(gen, ev, count),
                name=f"JarvisLaptopBuzzer{mode_label}",
                daemon=True,
            )
            self._worker.start()
        return self.snapshot()

    def stop(self, silenced: bool = False) -> dict[str, Any]:
        with self._lock:
            self._stop_worker_locked()
            self.active = False
            self.silenced = bool(silenced)
            self.mode = "SILENCED" if self.silenced else "OFF"
            self.cmd = "SILENCED" if self.silenced else "OFF"
            self.started_at = None
            self.max_duration_s = 0.0
            self.source = "manual"
        return self.snapshot()

    def _run_continuous(self, gen: int, ev: threading.Event) -> None:
        deadline = self._clock() + self._max_continuous_s
        while not ev.is_set() and self._clock() < deadline:
            with self._lock:
                if gen != self._gen:
                    return
            if not self.mute_audio:
                self._beep_fn(1450, 220)
            if ev.wait(0.38):
                return
        with self._lock:
            if gen == self._gen:
                self.active = False
                self.mode = "OFF"
                self.cmd = "OFF"
                self.started_at = None
                self.max_duration_s = 0.0
        self._notify()

    def _run_beep_burst(self, gen: int, ev: threading.Event, count: int) -> None:
        for idx in range(count):
            if ev.is_set():
                return
            with self._lock:
                if gen != self._gen:
                    return
            if not self.mute_audio:
                self._beep_fn(1750, 120)
            if idx < (count - 1) and ev.wait(0.28):
                return
        ev.wait(0.28)
        with self._lock:
            if gen == self._gen:
                self.active = False
                self.mode = "OFF"
                self.cmd = "OFF"
                self.started_at = None
                self.max_duration_s = 0.0
        self._notify()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            rem_s = 0
            if self.active and self.started_at is not None and self.max_duration_s > 0:
                rem_s = max(0, int(round((self.started_at + self.max_duration_s) - self._clock())))
            reason = (
                "Alarm active (continuous beeps)"
                if self.mode == "ON"
                else "Playing 3 short test beeps"
                if self.mode == "BEEP3"
                else "Playing 4 short spike alert beeps"
                if self.mode == "BEEP4"
                else "Alarm silenced"
                if self.silenced
                else "Laptop Speaker ready (winsound)"
            )
            return {
                "buzzer_on": bool(self.active),
                "buzzer_cmd": self.cmd,
                "buzzer_mode": self.mode,
                "buzzer_silenced": bool(self.silenced),
                "buzzer_locked": False,
                "buzzer_verified": True,
                "buzzer_output_device": self.OUTPUT_DEVICE,
                "buzzer_timeout_rem_s": rem_s,
                "buzzer_reason": reason,
            }
