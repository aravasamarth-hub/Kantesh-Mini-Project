"""Modular Personal Laptop Assistant Tools (extends LaptopController cleanly with psutil telemetry & reminders)."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import psutil

from backend.config import PROJECT_ROOT
from backend.database.db import Database
from voice_assistant.laptop_controller import LaptopController


def _check_internet(timeout_s: float = 1.5) -> tuple[bool, str]:
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53), ("api.telegram.org", 443)):
        try:
            with socket.create_connection((host, port), timeout=timeout_s):
                return True, f"Connected (verified TCP reachability to {host}:{port})"
        except OSError:
            continue
    return False, "Offline (no route to external DNS/HTTPS endpoints)"


class JarvisLaptopTools(LaptopController):
    """Extends allowlisted desktop actions with psutil hardware status, timers, and SQLite reminders."""

    def execute_extended(
        self,
        intent: str,
        *,
        db: Database,
        argument: str = "",
        confirmed: bool = False,
        require_confirmation: bool = True,
        favorite_music: str = "lofi instrumental focus",
        duration_seconds: int | None = None,
        latest_state: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if intent == "laptop_battery":
            bat = psutil.sensors_battery()
            if bat is None:
                return {"executed": True, "needs_confirmation": False, "app": "Battery", "message": "Battery telemetry is not exposed by ACPI on this device, Sir."}
            plug = "plugged in" if bat.power_plugged else "on battery"
            return {
                "executed": True,
                "needs_confirmation": False,
                "app": "Battery",
                "message": f"Laptop battery is at {round(bat.percent)}% and {plug}, Sir.",
            }

        if intent == "laptop_cpu":
            cpu_pct = psutil.cpu_percent(interval=0.15)
            cores = psutil.cpu_count(logical=True) or os.cpu_count() or 1
            return {
                "executed": True,
                "needs_confirmation": False,
                "app": "CPU",
                "message": f"Current CPU load is {cpu_pct:.1f}% across {cores} logical threads, Sir.",
            }

        if intent == "laptop_ram":
            vm = psutil.virtual_memory()
            used_gb = (vm.total - vm.available) / (1024 ** 3)
            tot_gb = vm.total / (1024 ** 3)
            avail_gb = vm.available / (1024 ** 3)
            return {
                "executed": True,
                "needs_confirmation": False,
                "app": "Memory",
                "message": f"RAM usage is {vm.percent:.0f}% ({used_gb:.1f} GB used of {tot_gb:.1f} GB; {avail_gb:.1f} GB free), Sir.",
            }

        if intent == "laptop_internet":
            online, detail = _check_internet()
            return {
                "executed": True,
                "needs_confirmation": False,
                "app": "Network",
                "online": online,
                "message": f"Internet status, Sir: {detail}.",
            }

        if intent == "laptop_open_explorer":
            os.startfile(str(PROJECT_ROOT))
            return {"executed": True, "needs_confirmation": False, "app": "File Explorer", "message": "Opening File Explorer, Sir."}

        if intent == "laptop_open_arduino":
            candidates = [
                Path(os.environ.get("LOCALAPPDATA", "")) / r"Programs\Arduino IDE\Arduino IDE.exe",
                Path(os.environ.get("ProgramFiles", "")) / r"Arduino IDE\Arduino IDE.exe",
                Path(os.environ.get("ProgramFiles(x86)", "")) / r"Arduino\arduino.exe",
            ]
            exe = next((str(p) for p in candidates if p.exists()), shutil.which("arduino-ide") or shutil.which("arduino"))
            if not exe:
                return {"executed": False, "needs_confirmation": False, "app": "Arduino IDE", "message": "Arduino IDE executable was not found in default paths, Sir."}
            subprocess.Popen([exe])
            return {"executed": True, "needs_confirmation": False, "app": "Arduino IDE", "message": "Opening Arduino IDE, Sir."}

        if intent == "laptop_open_edge":
            edge_paths = [
                Path(os.environ.get("ProgramFiles(x86)", "")) / r"Microsoft\Edge\Application\msedge.exe",
                Path(os.environ.get("ProgramFiles", "")) / r"Microsoft\Edge\Application\msedge.exe",
            ]
            exe = next((str(p) for p in edge_paths if p.exists()), shutil.which("msedge"))
            if exe:
                subprocess.Popen([exe])
            else:
                subprocess.Popen(["cmd", "/c", "start", "msedge"])
            return {"executed": True, "needs_confirmation": False, "app": "Microsoft Edge", "message": "Opening Microsoft Edge, Sir."}

        if intent in ("laptop_open_word", "laptop_open_excel", "laptop_open_powerpoint"):
            office_map = {
                "laptop_open_word": ("Microsoft Word", "winword.exe"),
                "laptop_open_excel": ("Microsoft Excel", "excel.exe"),
                "laptop_open_powerpoint": ("Microsoft PowerPoint", "powerpnt.exe"),
            }
            app_lbl, exe_name = office_map[intent]
            found = shutil.which(exe_name)
            if not found:
                for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
                    if base:
                        hit = next(Path(base).glob(f"Microsoft Office*/root/Office*/{exe_name}"), None)
                        if hit and hit.exists():
                            found = str(hit)
                            break
            if not found:
                return {"executed": False, "needs_confirmation": False, "app": app_lbl, "message": f"{app_lbl} is not installed in standard Office paths, Sir."}
            subprocess.Popen([found])
            return {"executed": True, "needs_confirmation": False, "app": app_lbl, "message": f"Opening {app_lbl}, Sir."}

        if intent == "laptop_storage":
            root_drive = Path(PROJECT_ROOT).anchor or "C:\\"
            usage = psutil.disk_usage(root_drive)
            free_gb = usage.free / (1024 ** 3)
            tot_gb = usage.total / (1024 ** 3)
            return {
                "executed": True,
                "needs_confirmation": False,
                "app": "Storage",
                "message": f"Drive {root_drive} has {free_gb:.1f} GB free out of {tot_gb:.1f} GB ({usage.percent:.0f}% used), Sir.",
            }

        if intent == "laptop_wifi":
            online, detail = _check_internet()
            wifi_ssid = "Unknown / Ethernet"
            try:
                out = subprocess.check_output(
                    ["netsh", "wlan", "show", "interfaces"],
                    text=True,
                    timeout=1.5,
                    stderr=subprocess.DEVNULL,
                )
                for line in out.splitlines():
                    if "SSID" in line and "BSSID" not in line and ":" in line:
                        wifi_ssid = line.split(":", 1)[1].strip() or wifi_ssid
                        break
            except Exception:
                pass
            return {
                "executed": True,
                "needs_confirmation": False,
                "app": "Wi-Fi",
                "message": f"Wi-Fi network: {wifi_ssid}; connectivity: {detail}, Sir.",
            }

        if intent in ("laptop_brightness_up", "laptop_brightness_down"):
            delta = "+10" if intent == "laptop_brightness_up" else "-10"
            try:
                ps_cmd = (
                    "$b = (Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness; "
                    f"$n = [Math]::Max(10, [Math]::Min(100, $b {delta})); "
                    "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, $n); "
                    "Write-Output $n"
                )
                out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps_cmd], text=True, timeout=2.5).strip()
                return {"executed": True, "needs_confirmation": False, "app": "Display", "message": f"Adjusted screen brightness to {out}%, Sir."}
            except Exception:
                return {"executed": False, "needs_confirmation": False, "app": "Display", "message": "Brightness adjustment via WMI is not supported on this display driver, Sir."}

        if intent == "laptop_screenshot":
            if require_confirmation and not confirmed:
                return {
                    "executed": False,
                    "needs_confirmation": True,
                    "app": "Screenshot",
                    "message": "Confirm screen capture on your laptop, Sir?",
                }
            from PIL import ImageGrab

            cap_dir = PROJECT_ROOT / "data" / "captures"
            cap_dir.mkdir(parents=True, exist_ok=True)
            fname = cap_dir / f"jarvis_capture_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            img = ImageGrab.grab()
            img.save(str(fname))
            return {"executed": True, "needs_confirmation": False, "app": "Screenshot", "path": str(fname), "message": f"Saved screen capture to {fname.name}, Sir."}

        if intent == "laptop_set_timer":
            secs = duration_seconds or 60
            due = (datetime.now(timezone.utc) + timedelta(seconds=secs)).isoformat()
            label = argument.strip() or f"{secs}s Timer"
            db.add_reminder(f"Timer: {label}", due)
            mins_txt = f"{secs // 60} minute(s)" if secs % 60 == 0 else f"{secs} seconds"
            return {"executed": True, "needs_confirmation": False, "app": "Timer", "message": f"Timer set for {mins_txt}, Sir."}

        if intent == "laptop_set_reminder":
            secs = duration_seconds or 300
            due = (datetime.now(timezone.utc) + timedelta(seconds=secs)).isoformat()
            title = argument.strip() or "JARVIS Reminder"
            db.add_reminder(title, due)
            return {"executed": True, "needs_confirmation": False, "app": "Reminder", "message": f"Saved reminder '{title}', Sir."}

        if intent == "laptop_read_report":
            st = latest_state or {}
            logs = db.get_notification_logs(limit=1)
            if logs:
                latest_msg = logs[0].get("message_preview", "").replace("\n", " | ")
                return {"executed": True, "needs_confirmation": False, "app": "Report", "message": f"Latest report summary, Sir: {latest_msg}"}
            t = st.get("temperature_c")
            h = st.get("humidity_pct")
            return {
                "executed": True,
                "needs_confirmation": False,
                "app": "Report",
                "message": (
                    f"Latest room metrics, Sir: Temperature {t if t is not None else 'UNAVAILABLE'}°C, "
                    f"Humidity {h if h is not None else 'UNAVAILABLE'}%, ESP32={'ONLINE' if st.get('esp32_connected') else 'OFFLINE'}."
                ),
            }

        return self.execute(
            intent,
            argument=argument,
            confirmed=confirmed,
            require_confirmation=require_confirmation,
            favorite_music=favorite_music,
        )


__all__ = ["JarvisLaptopTools", "LaptopController", "is_local_client"]
