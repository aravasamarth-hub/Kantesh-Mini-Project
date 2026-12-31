"""Allowlisted, localhost-only Windows Laptop Controller for NOVA AI (no arbitrary shell execution)."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import urllib.parse
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.config import PROJECT_ROOT

SENSITIVE_LAPTOP_INTENTS = {
    "laptop_open_chrome",
    "laptop_open_vscode",
    "laptop_open_antigravity",
    "laptop_open_project_folder",
}

APP_INTENT_LABELS = {
    "laptop_open_chrome": "Google Chrome",
    "laptop_open_youtube": "YouTube",
    "laptop_open_calculator": "Windows Calculator",
    "laptop_open_notepad": "Windows Notepad",
    "laptop_open_vscode": "Visual Studio Code",
    "laptop_open_antigravity": "Google Antigravity",
    "laptop_open_project_folder": "SmartRoom-AI Project Folder",
}


def is_local_client(client_host: str | None) -> bool:
    """Strictly reject remote LAN clients for desktop automation."""
    return (client_host or "") in ("127.0.0.1", "::1", "localhost", "testclient")


def _send_vk(vk_code: int) -> None:
    if os.name != "nt":
        return
    ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk_code, 0, 2, 0)


class LaptopController:
    """Executes only explicitly allowlisted local desktop & media actions."""

    def __init__(self, dashboard_url: str = "http://127.0.0.1:8000", dry_run: bool = False) -> None:
        self.dashboard_url = dashboard_url
        self.dry_run = dry_run

    def execute(
        self,
        intent: str,
        argument: str = "",
        confirmed: bool = False,
        require_confirmation: bool = True,
        favorite_music: str = "lofi instrumental focus",
    ) -> dict[str, Any]:
        allowed_intents = {
            "tell_time_date",
            "laptop_open_chrome",
            "laptop_open_youtube",
            "laptop_open_calculator",
            "laptop_open_notepad",
            "laptop_open_vscode",
            "laptop_open_antigravity",
            "laptop_open_project_folder",
            "laptop_search_google",
            "laptop_search_youtube",
            "laptop_play_music",
            "laptop_media_toggle",
            "laptop_volume_up",
            "laptop_volume_down",
            "laptop_mute_toggle",
        }
        if intent not in allowed_intents:
            raise ValueError(f"Intent '{intent}' is not in the laptop automation allowlist.")

        if intent == "tell_time_date":
            now = datetime.now()
            return {
                "executed": True,
                "needs_confirmation": False,
                "app": "clock",
                "message": now.strftime("It is %I:%M %p on %A, %d %B %Y, Sir."),
            }

        if require_confirmation and intent in SENSITIVE_LAPTOP_INTENTS and not confirmed:
            label = APP_INTENT_LABELS.get(intent, intent)
            return {
                "executed": False,
                "needs_confirmation": True,
                "app": label,
                "pending_intent": intent,
                "message": f"Sir, please confirm before opening {label} on your laptop.",
            }

        if self.dry_run:
            return {
                "executed": True,
                "needs_confirmation": False,
                "app": intent,
                "message": f"Confirmed and prepared {intent}, Sir.",
            }

        if intent == "laptop_open_calculator":
            subprocess.Popen(["calc.exe"])
            return {"executed": True, "needs_confirmation": False, "app": "Calculator", "message": "Opening Windows Calculator, Sir."}

        if intent == "laptop_open_notepad":
            subprocess.Popen(["notepad.exe"])
            return {"executed": True, "needs_confirmation": False, "app": "Notepad", "message": "Opening Notepad, Sir."}

        if intent == "laptop_open_chrome":
            chrome_candidates = [
                Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
                Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            ]
            exe = next((str(p) for p in chrome_candidates if p.exists()), shutil.which("chrome"))
            if exe:
                subprocess.Popen([exe])
            else:
                webbrowser.open("https://www.google.com")
            return {"executed": True, "needs_confirmation": False, "app": "Chrome", "message": "Opening Google Chrome, Sir."}

        if intent == "laptop_open_youtube":
            webbrowser.open("https://www.youtube.com")
            return {"executed": True, "needs_confirmation": False, "app": "YouTube", "message": "Opening YouTube in your browser, Sir."}

        if intent == "laptop_open_vscode":
            exe = shutil.which("code") or shutil.which("code.cmd")
            if not exe:
                local_vs = Path(os.environ.get("LOCALAPPDATA", "")) / r"Programs\Microsoft VS Code\Code.exe"
                exe = str(local_vs) if local_vs.exists() else None
            if not exe:
                return {"executed": False, "needs_confirmation": False, "app": "VS Code", "message": "VS Code executable was not found in your standard paths, Sir."}
            subprocess.Popen([exe, str(PROJECT_ROOT)])
            return {"executed": True, "needs_confirmation": False, "app": "VS Code", "message": "Opening Visual Studio Code, Sir."}

        if intent == "laptop_open_antigravity":
            local_ag = Path(os.environ.get("LOCALAPPDATA", "")) / r"Programs\Antigravity\Antigravity.exe"
            exe = shutil.which("antigravity") or (str(local_ag) if local_ag.exists() else None)
            if not exe:
                return {"executed": False, "needs_confirmation": False, "app": "Antigravity", "message": "Antigravity launcher was not found in PATH or AppData, Sir."}
            subprocess.Popen([exe, str(PROJECT_ROOT)])
            return {"executed": True, "needs_confirmation": False, "app": "Antigravity", "message": "Opening Google Antigravity, Sir."}

        if intent == "laptop_open_project_folder":
            os.startfile(str(PROJECT_ROOT))
            return {"executed": True, "needs_confirmation": False, "app": "Project Folder", "message": "Opening the SmartRoom-AI project folder, Sir."}

        if intent == "laptop_search_google":
            q = argument.strip()
            if not q:
                return {"executed": False, "needs_confirmation": False, "app": "Google Search", "message": "What would you like me to search on Google, Sir?"}
            webbrowser.open(f"https://www.google.com/search?q={urllib.parse.quote_plus(q)}")
            return {"executed": True, "needs_confirmation": False, "app": "Google Search", "message": f"Searching Google for {q}, Sir."}

        if intent == "laptop_search_youtube":
            q = argument.strip()
            if not q:
                return {"executed": False, "needs_confirmation": False, "app": "YouTube Search", "message": "What would you like me to search on YouTube, Sir?"}
            webbrowser.open(f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}")
            return {"executed": True, "needs_confirmation": False, "app": "YouTube Search", "message": f"Searching YouTube for {q}, Sir."}

        if intent == "laptop_play_music":
            query = argument.strip() or favorite_music
            webbrowser.open(f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}")
            return {"executed": True, "needs_confirmation": False, "app": "YouTube", "query": query, "url": f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}", "message": f"Searching regular YouTube for {query}, Sir."}

        if intent == "laptop_media_toggle":
            _send_vk(0xB3)  # VK_MEDIA_PLAY_PAUSE
            return {"executed": True, "needs_confirmation": False, "app": "Media Control", "message": "Toggled media playback, Sir."}

        if intent == "laptop_volume_up":
            for _ in range(3):
                _send_vk(0xAF)  # VK_VOLUME_UP
            return {"executed": True, "needs_confirmation": False, "app": "System Volume", "message": "Increased laptop volume, Sir."}

        if intent == "laptop_volume_down":
            for _ in range(3):
                _send_vk(0xAE)  # VK_VOLUME_DOWN
            return {"executed": True, "needs_confirmation": False, "app": "System Volume", "message": "Decreased laptop volume, Sir."}

        if intent == "laptop_mute_toggle":
            _send_vk(0xAD)  # VK_VOLUME_MUTE
            return {"executed": True, "needs_confirmation": False, "app": "System Audio", "message": "Toggled system audio mute, Sir."}

        raise ValueError(f"Intent '{intent}' is not in the laptop automation allowlist.")
