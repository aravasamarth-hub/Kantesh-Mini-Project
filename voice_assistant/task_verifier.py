"""Result Verification Layer for JARVIS AI Automated Tasks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class TaskVerification:
    ok: bool
    verified: bool
    summary: str
    detail: dict[str, Any]


class TaskVerifier:
    """Validates execution payloads and produces honest user-facing reports."""

    @staticmethod
    def verify(tool: str, raw_result: dict[str, Any]) -> TaskVerification:
        if not raw_result:
            return TaskVerification(False, False, "Task returned no output.", {})

        ok = bool(raw_result.get("ok", raw_result.get("executed", False)))
        verified = bool(raw_result.get("verified", ok))
        msg = str(raw_result.get("message") or ("Task completed." if ok else "Task could not be completed."))

        if raw_result.get("blocked_captcha"):
            return TaskVerification(False, False, msg, raw_result)
        if raw_result.get("needs_confirmation"):
            return TaskVerification(False, False, msg, raw_result)

        # Ensure YouTube tasks never report success against music.youtube.com
        url = str(raw_result.get("url") or "").lower()
        if "music.youtube.com" in url:
            return TaskVerification(
                False,
                False,
                "Blocked unintended redirect to YouTube Music; regular YouTube is required.",
                raw_result,
            )

        return TaskVerification(ok=ok, verified=verified, summary=msg, detail=raw_result)
