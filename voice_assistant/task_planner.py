"""Structured Multi-Step Task Planner for JARVIS AI (Fast Deterministic + AI-Assisted Fallback)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from voice_assistant.task_executor import ALLOWED_PLANNER_TOOLS

_NUMBER_WORDS = {
    "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15,
    "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45, "sixty": 60,
}

_CONFIRM_SENSITIVE_ACTION_RE = re.compile(
    r"\b(?:send\s+(?:an?\s+)?email|email\s+\w+|post\s+to|publish|tweet|delete\s+file|remove\s+file|"
    r"overwrite\s+file|buy|purchase|pay\b|checkout|install\s+software|format\s+drive)\b",
    flags=re.IGNORECASE,
)


@dataclass
class TaskStep:
    tool: str
    params: dict[str, Any]
    progress_label: str


@dataclass
class TaskPlan:
    is_task: bool
    steps: list[TaskStep] = field(default_factory=list)
    progress_label: str = ""
    requires_confirmation: bool = False
    confirmation_reason: str = ""
    source: str = "none"


def _parse_minutes_or_seconds(text: str) -> int | None:
    low = (text or "").lower()
    m = re.search(r"(\d+)\s*(hour|hours|hr|minute|minutes|min|second|seconds|sec)\b", low)
    if m:
        n = int(m.group(1))
        u = m.group(2)
        if u.startswith(("hour", "hr")):
            return n * 3600
        if u.startswith("min"):
            return n * 60
        return n
    for word, val in _NUMBER_WORDS.items():
        m2 = re.search(rf"\b{re.escape(word)}\s+(hour|hours|minute|minutes|min|second|seconds|sec)\b", low)
        if m2:
            u = m2.group(1)
            if u.startswith("hour"):
                return val * 3600
            if u.startswith("min"):
                return val * 60
            return val
    return None


class TaskPlanner:
    """Plans safe allowlisted desktop/browser/reminder workflows cleanly before calling general chat."""

    @staticmethod
    def needs_safety_confirmation(text: str) -> str | None:
        m = _CONFIRM_SENSITIVE_ACTION_RE.search(text or "")
        if not m:
            return None
        return (
            f"Safety confirmation required before '{m.group(0)}' "
            "(external messages, file deletion, purchases, settings, or installs require explicit approval)."
        )

    @classmethod
    def plan_fast(cls, text: str) -> TaskPlan:
        raw = (text or "").strip()
        low = raw.lower()
        if not raw:
            return TaskPlan(is_task=False)

        confirm_reason = cls.needs_safety_confirmation(raw)
        if confirm_reason:
            return TaskPlan(
                is_task=True,
                requires_confirmation=True,
                confirmation_reason=confirm_reason,
                progress_label="Awaiting confirmation...",
                source="safety_gate",
            )

        # 1. "Open Notepad and write hello world" / "Write <text> in Notepad"
        m_np = re.search(
            r"(?:open|launch)\s+notepad(?:\s+and)?\s+(?:write|type|note)\s+(.+)$",
            raw,
            flags=re.IGNORECASE,
        ) or re.search(
            r"(?:write|type|note)\s+(.+?)\s+(?:in|on|into)\s+notepad\b",
            raw,
            flags=re.IGNORECASE,
        )
        if m_np:
            note_txt = m_np.group(1).strip(" .\"'")
            return TaskPlan(
                is_task=True,
                steps=[TaskStep("desktop.notepad_write", {"text": note_txt}, "Writing your note in Notepad...")],
                progress_label="Writing your note...",
                source="deterministic_task",
            )

        # 2. "Open Calculator and calculate 125 multiplied by 45" / "Compute 125 * 45"
        m_calc = re.search(
            r"(?:open|launch)\s+(?:windows\s+)?calc(?:ulator)?\s+(?:and\s+)?(?:calculate|compute|solve|evaluate|find)\s+(.+)$",
            raw,
            flags=re.IGNORECASE,
        )
        if m_calc:
            expr = m_calc.group(1).strip(" ?.")
            return TaskPlan(
                is_task=True,
                steps=[TaskStep("desktop.calculator_compute", {"expr": expr}, f"Opening Calculator to compute {expr}...")],
                progress_label="Opening Calculator...",
                source="deterministic_task",
            )

        # Pure short arithmetic expression ("what is 125 multiplied by 45" / "calculate 19 * 24")
        m_math = re.match(
            r"^(?:what(?:'s|\s+is)|calculate|compute|solve)\s+([-+]?\d+(?:\.\d+)?(?:\s*(?:multiplied\s+by|divided\s+by|plus|minus|times|over|[+\-*/×])\s*[-+]?\d+(?:\.\d+)?)+)\s*[?.]?$",
            low,
        )
        if m_math:
            expr = m_math.group(1).strip()
            return TaskPlan(
                is_task=True,
                steps=[TaskStep("desktop.calculator_compute", {"expr": expr}, f"Calculating {expr}...")],
                progress_label="Calculating...",
                source="deterministic_task",
            )

        # 3. Regular YouTube ("Open YouTube and search ESP32 tutorials" / "Play X on YouTube")
        m_yt_search = re.search(
            r"(?:open|launch|go\s+to)?\s*youtube\s+(?:and\s+)?(?:search(?:\s+for)?|find|look\s+up)\s+(.+)$",
            raw,
            flags=re.IGNORECASE,
        ) or re.search(
            r"(?:search|find)\s+(?:on\s+)?youtube\s+(?:for\s+)?(.+)$",
            raw,
            flags=re.IGNORECASE,
        )
        if m_yt_search:
            q = m_yt_search.group(1).strip(" .")
            return TaskPlan(
                is_task=True,
                steps=[TaskStep("browser.search_youtube", {"query": q}, f"Searching YouTube for {q}...")],
                progress_label="Searching YouTube...",
                source="deterministic_task",
            )

        m_yt_play = re.search(
            r"^play\s+(?:a\s+video\s+(?:about|of|on)\s+)?(.+?)(?:\s+on\s+youtube|\s+video)?$",
            raw,
            flags=re.IGNORECASE,
        )
        if m_yt_play and ("youtube" in low or "video" in low or "tutorial" in low or "music" in low or "song" in low):
            q = re.sub(r"\s+on\s+youtube$", "", m_yt_play.group(1), flags=re.IGNORECASE).strip(" .")
            if q and not any(w in low for w in ("pause", "resume", "stop", "music app")):
                return TaskPlan(
                    is_task=True,
                    steps=[TaskStep("browser.play_youtube", {"query": q}, f"Playing {q} on regular YouTube...")],
                    progress_label="Opening YouTube...",
                    source="deterministic_task",
                )

        if any(k in low for k in ("pause the video", "pause video", "pause youtube")):
            return TaskPlan(True, [TaskStep("browser.youtube_control", {"control": "pause"}, "Pausing YouTube video...")], "Pausing video...", source="deterministic_task")
        if any(k in low for k in ("resume the video", "resume video", "resume youtube", "continue video")):
            return TaskPlan(True, [TaskStep("browser.youtube_control", {"control": "resume"}, "Resuming YouTube video...")], "Resuming video...", source="deterministic_task")
        if any(k in low for k in ("stop playback", "stop video", "stop youtube")):
            return TaskPlan(True, [TaskStep("browser.youtube_control", {"control": "stop"}, "Stopping YouTube playback...")], "Stopping playback...", source="deterministic_task")
        if any(k in low for k in ("go full screen", "fullscreen video", "full screen video", "youtube full screen")):
            return TaskPlan(True, [TaskStep("browser.youtube_control", {"control": "fullscreen"}, "Toggling YouTube full screen...")], "Toggling full screen...", source="deterministic_task")

        # 4. Google search ("Search Google for indoor air pollution")
        m_gg = re.search(
            r"(?:search\s+google\s+(?:for\s+)?|google\s+(?:for\s+)?|look\s+up\s+on\s+google\s+)(.+)$",
            raw,
            flags=re.IGNORECASE,
        )
        if m_gg:
            q = m_gg.group(1).strip(" .?")
            return TaskPlan(
                is_task=True,
                steps=[TaskStep("browser.search_google", {"query": q}, f"Searching Google for {q}...")],
                progress_label="Searching Google...",
                source="deterministic_task",
            )

        # 5. Volume percentage ("Increase volume to 50 percent" / "Set volume to 70%")
        m_vol = re.search(
            r"(?:set|increase|decrease|change|adjust|turn)\s+(?:the\s+|laptop\s+|system\s+)?volume\s+(?:to\s+)?(\d{1,3})\s*(?:%|percent)?",
            low,
        )
        if m_vol:
            pct = max(0, min(100, int(m_vol.group(1))))
            return TaskPlan(
                is_task=True,
                steps=[TaskStep("desktop.set_volume", {"percent": pct}, f"Setting laptop volume to {pct}%...")],
                progress_label=f"Setting volume to {pct}%...",
                source="deterministic_task",
            )

        # 6. Timed reminder ("Create a reminder in ten minutes" / "Create a reminder to check sensors in 10 minutes")
        if any(k in low for k in ("create a reminder", "create reminder", "add a reminder", "set reminder", "set a reminder")):
            secs = _parse_minutes_or_seconds(low) or 600
            title_m = re.search(r"reminder\s+(?:to|about|for)\s+(.+?)(?:\s+in\s+\w+\s+(?:minutes?|mins?|seconds?|secs?|hours?)|$)", raw, flags=re.IGNORECASE)
            title = title_m.group(1).strip() if title_m and "minute" not in title_m.group(1).lower() else "JARVIS Reminder"
            return TaskPlan(
                is_task=True,
                steps=[TaskStep("assistant.create_reminder", {"title": title, "duration_seconds": secs}, "Saving persistent reminder...")],
                progress_label="Creating reminder...",
                source="deterministic_task",
            )

        return TaskPlan(is_task=False)

    @classmethod
    async def plan_with_ai_if_actionable(cls, text: str, ai_engine: Any) -> TaskPlan:
        """
        Priority 4 AI-assisted interpreter ONLY for unfamiliar requests containing action verbs
        that did not match Priority 1-3 deterministic rules.
        Strictly validates output JSON against ALLOWED_PLANNER_TOOLS.
        """
        fast = cls.plan_fast(text)
        if fast.is_task:
            return fast

        low = (text or "").lower()
        action_hints = (
            "notepad", "calculator", "youtube", "google", "volume", "remind",
            "write ", "type ", "note ", "watch ", "play ", "open my project",
        )
        if not any(h in low for h in action_hints):
            return TaskPlan(is_task=False)

        prompt = (
            "Classify this user request into ONE JSON object with keys {\"tool\": string, \"params\": object}. "
            f"Allowed tools: {sorted(ALLOWED_PLANNER_TOOLS)} or \"none\" if it is a question/conversation. "
            "Never invent shell tools. Return ONLY valid JSON.\n"
            f"Request: {text}"
        )
        try:
            res = await ai_engine.generate_chat(
                prompt=prompt,
                room_summary="Task Planner",
                language="en",
                ai_mode="offline",
                preferred_provider="ollama",
                fallback_enabled=True,
                allow_paid_fallback=False,
                address_as="Sir",
                detailed=False,
            )
            m = re.search(r"\{.*\}", res.text or "", flags=re.DOTALL)
            if not m:
                return TaskPlan(is_task=False)
            obj = json.loads(m.group(0))
            tool = str(obj.get("tool") or "").strip()
            params = obj.get("params") if isinstance(obj.get("params"), dict) else {}
            if tool in ALLOWED_PLANNER_TOOLS:
                return TaskPlan(
                    is_task=True,
                    steps=[TaskStep(tool, params, f"Executing {tool.split('.')[-1].replace('_', ' ')}...")],
                    progress_label=f"Working ({tool.split('.')[-1].replace('_', ' ')})...",
                    source="ai_task_planner",
                )
        except Exception:
            pass
        return TaskPlan(is_task=False)
