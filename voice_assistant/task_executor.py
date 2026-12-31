"""Allowlisted Task Executor dispatching BrowserController, DesktopController & Assistant tools."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from backend.database.db import Database
from voice_assistant.browser_controller import BrowserController
from voice_assistant.desktop_controller import DesktopController
from voice_assistant.task_verifier import TaskVerification, TaskVerifier

ALLOWED_PLANNER_TOOLS = frozenset(
    {
        "browser.open_youtube",
        "browser.search_youtube",
        "browser.play_youtube",
        "browser.youtube_control",
        "browser.search_google",
        "desktop.notepad_write",
        "desktop.calculator_compute",
        "desktop.set_volume",
        "desktop.open_project_folder",
        "assistant.create_reminder",
    }
)


class TaskExecutor:
    """Executes structured allowlisted tool calls and verifies their outcomes."""

    def __init__(
        self,
        *,
        browser: BrowserController | None = None,
        desktop: DesktopController | None = None,
        dry_run: bool = False,
    ) -> None:
        self.dry_run = dry_run
        self.browser = browser or BrowserController(headless=False, dry_run=dry_run)
        self.desktop = desktop or DesktopController(dry_run=dry_run)
        self.verifier = TaskVerifier()

    def execute_step(
        self,
        tool: str,
        params: dict[str, Any],
        *,
        db: Database | None = None,
    ) -> TaskVerification:
        if tool not in ALLOWED_PLANNER_TOOLS:
            return TaskVerification(
                False,
                False,
                f"Blocked unsupported or unapproved tool '{tool}', Sir.",
                {"tool": tool},
            )

        raw: dict[str, Any]
        if tool == "browser.open_youtube":
            raw = self.browser.open_youtube()
        elif tool == "browser.search_youtube":
            raw = self.browser.search_youtube(str(params.get("query") or ""))
        elif tool == "browser.play_youtube":
            raw = self.browser.play_youtube_video(str(params.get("query") or ""))
        elif tool == "browser.youtube_control":
            raw = self.browser.youtube_control(str(params.get("control") or "pause"))
        elif tool == "browser.search_google":
            raw = self.browser.search_google(str(params.get("query") or ""))
        elif tool == "desktop.notepad_write":
            raw = self.desktop.open_notepad_and_write(str(params.get("text") or ""))
        elif tool == "desktop.calculator_compute":
            raw = self.desktop.open_calculator_and_compute(str(params.get("expr") or ""))
        elif tool == "desktop.set_volume":
            raw = self.desktop.set_volume_percent(int(params.get("percent", 50)))
        elif tool == "desktop.open_project_folder":
            raw = self.desktop.execute("laptop_open_project_folder", confirmed=True, require_confirmation=False)
        elif tool == "assistant.create_reminder":
            secs = max(10, int(params.get("duration_seconds") or 600))
            title = str(params.get("title") or "JARVIS Reminder").strip()
            due_dt = datetime.now(timezone.utc) + timedelta(seconds=secs)
            if db is not None:
                db.add_reminder(title, due_dt.isoformat())
            local_due = due_dt.astimezone().strftime("%I:%M %p")
            mins_lbl = f"{secs // 60} minute(s)" if secs % 60 == 0 else f"{secs} seconds"
            raw = {
                "executed": True,
                "verified": True,
                "title": title,
                "due_at": due_dt.isoformat(),
                "message": f"Created persistent reminder '{title}' for {mins_lbl} (due at {local_due}), Sir.",
            }
        else:
            raw = {"executed": False, "message": "Unsupported tool"}

        return self.verifier.verify(tool, raw)
