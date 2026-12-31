"""Non-blocking 10-minute (600s) JARVIS active session & standby state manager."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

SESSION_DURATION_SECONDS = 600.0  # Exactly 10 minutes
WAKE_ACK_MESSAGE = "Yes Sir, I am listening."
STANDBY_MESSAGE = "Sir, I am entering standby mode."


class JarvisSessionManager:
    """
    Manages JARVIS AI active listening window independently from room sensors/actuators:
      - Starts in 'standby' waiting for wake word or manual activation.
      - On activation ('Hey Jarvis', 'Jarvis', 'Hello Jarvis', 'Activate Jarvis', or manual trigger),
        remains active for 600 seconds accepting consecutive commands without repeating wake word.
      - 'Stay active' resets countdown to 600s; 'Go to sleep' immediately enters standby.
      - Non-blocking timeout check returns STANDBY_MESSAGE once when 600s expires.
    """

    def __init__(
        self,
        duration_seconds: float = SESSION_DURATION_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.duration_seconds = float(duration_seconds)
        self._clock = clock
        self._lock = threading.Lock()
        self._active: bool = False
        self._activated_at: float | None = None
        self._expires_at: float | None = None
        self._last_timeout_notice: str | None = None

    def activate(self) -> dict[str, Any]:
        with self._lock:
            now = self._clock()
            self._active = True
            self._activated_at = now
            self._expires_at = now + self.duration_seconds
            self._last_timeout_notice = None
        return self.snapshot()

    def extend(self) -> dict[str, Any]:
        return self.activate()

    def enter_standby(self, announced: bool = True) -> dict[str, Any]:
        with self._lock:
            self._active = False
            self._expires_at = None
            self._last_timeout_notice = STANDBY_MESSAGE if announced else None
        return self.snapshot()

    def check_timeout(self) -> str | None:
        """Non-blocking timeout transition; returns STANDBY_MESSAGE once when timer expires."""
        with self._lock:
            if not self._active or self._expires_at is None:
                return None
            if self._clock() >= self._expires_at:
                self._active = False
                self._expires_at = None
                self._last_timeout_notice = STANDBY_MESSAGE
                return STANDBY_MESSAGE
            return None

    def is_active(self) -> bool:
        self.check_timeout()
        with self._lock:
            return self._active

    def consume_timeout_notice(self) -> str | None:
        with self._lock:
            msg = self._last_timeout_notice
            self._last_timeout_notice = None
            return msg

    def snapshot(self) -> dict[str, Any]:
        self.check_timeout()
        with self._lock:
            rem = 0
            if self._active and self._expires_at is not None:
                rem = max(0, int(round(self._expires_at - self._clock())))
            return {
                "status": "active" if self._active else "standby",
                "active": self._active,
                "remaining_s": rem,
                "duration_s": int(self.duration_seconds),
                "timeout_notice": self._last_timeout_notice,
            }
