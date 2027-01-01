"""
Hardware-ID-verified Serial Communication Bridge for Phase 8.

- Identifies ESP32 (CP210x VID 0x10C4 / PID 0xEA60) and Relay UNO (FTDI VID 0x0403 / PID 0x6001).
- Explicitly ignores CH340 (VID 0x1A86) used solely as MQ-135 5V USB power supply.
- Enforces single-process exclusive port locking and automatic serial reconnection.
- Executes temperature hysteresis dry-test control on the Relay UNO with 2s heartbeats
  and immediate safe release on missing, stale, or invalid DHT22 temperature.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import serial
import serial.tools.list_ports

from backend.config import PROJECT_ROOT, Settings

CH340_IGNORED_VID = 0x1A86
CH340_PID = 0x7523


@dataclass
class DetectedPorts:
    esp32_port: str | None
    esp32_hwid: str | None
    uno_port: str | None
    uno_hwid: str | None
    ignored_ports: list[dict[str, Any]]
    uno_is_ch340: bool = False


def identify_serial_ports(settings: Settings) -> DetectedPorts:
    """Identify verified ESP32 and Relay UNO ports by USB VID/PID (FTDI preferred, safe CH340 unified fallback)."""
    esp32_port: str | None = None
    esp32_hwid: str | None = None
    uno_port: str | None = None
    uno_hwid: str | None = None
    uno_is_ch340: bool = False
    ch340_candidates: list[Any] = []
    ignored: list[dict[str, Any]] = []

    for p in serial.tools.list_ports.comports():
        vid = p.vid
        pid = p.pid
        hwid = p.hwid or ""

        if vid == CH340_IGNORED_VID:
            ch340_candidates.append(p)
            continue

        if settings.esp32_serial_port and p.device.upper() == settings.esp32_serial_port.upper():
            if vid is None or vid == settings.esp32_usb_vid:
                esp32_port = p.device
                esp32_hwid = hwid
                continue

        if vid == settings.esp32_usb_vid and pid == settings.esp32_usb_pid:
            esp32_port = p.device
            esp32_hwid = hwid
            continue

        if settings.uno_relay_serial_port and p.device.upper() == settings.uno_relay_serial_port.upper():
            if vid is None or vid == settings.uno_relay_usb_vid:
                uno_port = p.device
                uno_hwid = hwid
                continue

        if vid == settings.uno_relay_usb_vid and pid == settings.uno_relay_usb_pid:
            uno_port = p.device
            uno_hwid = hwid

    if uno_port is None and settings.uno_allow_ch340_unified and ch340_candidates:
        first_ch = ch340_candidates[0]
        uno_port = first_ch.device
        uno_hwid = first_ch.hwid or ""
        uno_is_ch340 = True
        for extra in ch340_candidates[1:]:
            ignored.append(
                {
                    "device": extra.device,
                    "description": extra.description,
                    "hwid": extra.hwid or "",
                    "reason": "Extra CH340 port ignored",
                }
            )
    else:
        for ch in ch340_candidates:
            ignored.append(
                {
                    "device": ch.device,
                    "description": ch.description,
                    "hwid": ch.hwid or "",
                    "reason": "CH340 MQ-135 5V power supply only (never touched)",
                }
            )

    return DetectedPorts(
        esp32_port=esp32_port,
        esp32_hwid=esp32_hwid,
        uno_port=uno_port,
        uno_hwid=uno_hwid,
        ignored_ports=ignored,
        uno_is_ch340=uno_is_ch340,
    )


def _min_run_hold_reason(
    prev_commanded_on: bool,
    min_on_seconds: float,
    prev_on_duration_s: float | None,
) -> str | None:
    if (
        prev_commanded_on
        and min_on_seconds > 0.0
        and prev_on_duration_s is not None
        and prev_on_duration_s < min_on_seconds
    ):
        rem = max(1, int(math.ceil(min_on_seconds - prev_on_duration_s)))
        return f"FAN_MIN_RUN_HOLD_{rem}S"
    return None


def evaluate_relay_hysteresis(
    temp_c: float | None,
    dht_ok: bool,
    telemetry_age_s: float | None,
    prev_commanded_on: bool,
    high_thresh_c: float = 30.0,
    low_thresh_c: float = 28.0,
    max_stale_s: float = 6.0,
    mq_alert: bool = False,
    prev_on_duration_s: float | None = None,
    min_on_seconds: float = 0.0,
    emergency_active: bool = False,
    red_blinking: bool = False,
    mq2_alert: bool = False,
    emergency_only: bool = False,
) -> tuple[bool, str]:
    """
    Pure hysteresis decision for relay control:
      - Missing/stale telemetry -> immediate SAFE OFF
      - When emergency_only=True -> ON only on emergency / blinking Red LED / MQ-2 / MQ-135 alert
      - When emergency_only=False -> legacy 30C ON / 28C OFF hysteresis
    """
    if telemetry_age_s is None or telemetry_age_s > max_stale_s:
        return False, "SAFE_OFF_STALE_TELEMETRY"
    if emergency_only:
        if emergency_active or red_blinking or mq2_alert or mq_alert:
            return True, "EMERGENCY_FAN_ON"
        hold_reason = _min_run_hold_reason(prev_commanded_on, min_on_seconds, prev_on_duration_s)
        return (True, hold_reason) if hold_reason else (False, "NORMAL_NO_EMERGENCY_OFF")
    if mq_alert:
        return True, "AIR_SPIKE_FAN_ON"
    if not dht_ok or temp_c is None:
        return False, "SAFE_OFF_INVALID_TEMP"
    if temp_c >= high_thresh_c:
        return True, "TEMP_HIGH_ON"
    if temp_c <= low_thresh_c:
        hold_reason = _min_run_hold_reason(prev_commanded_on, min_on_seconds, prev_on_duration_s)
        return (True, hold_reason) if hold_reason else (False, "TEMP_LOW_OFF")
    return prev_commanded_on, "HYSTERESIS_HOLD"


def parse_uno_feedback_line(line: str) -> dict[str, str] | None:
    line = line.strip()
    if not any(line.startswith(p) for p in ("[BOOT]", "[ACK]", "[STATUS]", "[PONG]", "[WATCHDOG_TIMEOUT]")):
        return None
    fields: dict[str, str] = {}
    for part in line.split("|"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            fields[k.strip().split()[-1]] = v.strip()
    return fields


class SerialBridge:
    """Thread-safe serial manager owning COM4 (ESP32) and COM5 (Relay UNO) exclusively."""

    def __init__(self, settings: Settings, db: Any | None = None, lock_dir: Path | None = None) -> None:
        self.settings = settings
        self.db = db
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        if lock_dir is None and os.environ.get("PYTEST_CURRENT_TEST"):
            lock_dir = Path(tempfile.gettempdir()) / f"jarvis_pytest_lock_{os.getpid()}"
        self._lock_path = (lock_dir or (PROJECT_ROOT / "data")) / ".serial_bridge.lock"
        self._lock_fh: Any = None
        self._lock_acquired: bool = False

        self._esp_ser: serial.Serial | None = None
        self._uno_ser: serial.Serial | None = None
        self._last_esp_reconnect: float = 0.0
        self._last_uno_reconnect: float = 0.0
        self._last_uno_heartbeat: float = 0.0

        # Live hardware snapshots
        self.esp32_port: str | None = None
        self.esp32_hwid: str | None = None
        self.esp32_connected: bool = False
        self.esp32_error: str | None = "Hardware serial bridge not started"
        self.esp32_last_rx_ts: float | None = None
        self._esp_connect_ts: float | None = None
        self.latest_esp32: dict[str, Any] = {}

        self.uno_port: str | None = None
        self.uno_hwid: str | None = None
        self.uno_connected: bool = False
        self.uno_error: str | None = "Relay UNO not connected"
        self.uno_last_rx_ts: float | None = None
        self.uno_firmware_polarity: str = "UNKNOWN"
        self.installed_board: str = ""
        self.serial_error_count: int = 0
        self.brownout_count: int = 0
        self.last_reset_reason: str | None = None
        self._last_host_sync_ts: float = 0.0
        self._last_sent_host_sync: tuple[bool, bool, bool, bool, str] | None = None
        self._host_emergency: bool = False
        self._host_jarvis_status: str = "STANDBY"
        self._fan_auto_on_since: float | None = None
        self._last_emergency_ts: float | None = None
        self.min_fan_run_seconds: float = 15.0
        self.actuator_locked: bool = not settings.allow_relay_activation
        self.fan_auto_mode: bool = True
        self.manual_fan_on: bool = False
        self.relay_commanded: bool = False
        self.relay_feedback_mode: str = "COMMANDED_ONLY"
        self.relay_contact_state: str = "COMMANDED_ONLY (No D2 Feedback)"
        self.relay_reason: str = "ACTUATOR_SAFETY_LOCKED" if self.actuator_locked else "INIT_SAFE_OFF"
        self.buzzer_locked: bool = not settings.allow_buzzer_activation
        self.buzzer_on: bool = False
        self.buzzer_cmd: str = "OFF"
        self.buzzer_mode: str = "LOCKED_OFF" if self.buzzer_locked else "OFF"
        self.buzzer_silenced: bool = False
        self.buzzer_verified: bool = False
        self.buzzer_timeout_rem_s: int = 0
        self.buzzer_reason: str = "COMPATIBILITY_LOCK_ACTIVE" if self.buzzer_locked else "FIRMWARE_UNVERIFIED"
        self.d5_on: bool = False
        self.d5_mode: str = "OFF"
        self.d5_auto: bool = True
        self.d5_silenced: bool = False
        self.d5_timeout_rem_s: int = 0
        self.last_esp32_cmd_error: str | None = None
        self.ignored_ports: list[dict[str, Any]] = []

    def _acquire_process_lock(self) -> bool:
        if self._lock_acquired:
            return True
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fh = open(self._lock_path, "a+")
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            fh.seek(0)
            fh.truncate()
            fh.write(str(os.getpid()))
            fh.flush()
            self._lock_fh = fh
            self._lock_acquired = True
            return True
        except Exception as exc:
            self.esp32_error = f"Serial bridge lock held by another process: {exc}"
            return False

    def _release_process_lock(self) -> None:
        if self._lock_fh is not None:
            try:
                if os.name == "nt":
                    import msvcrt

                    self._lock_fh.seek(0)
                    msvcrt.locking(self._lock_fh.fileno(), msvcrt.LK_UNLCK, 1)
            except Exception:
                pass
            try:
                self._lock_fh.close()
            except Exception:
                pass
            self._lock_fh = None
            self._lock_acquired = False

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        if not self._acquire_process_lock():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="NovaSerialBridge", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._close_uno_safe()
        self._close_esp32()
        self._release_process_lock()

    def _close_esp32(self) -> None:
        with self._lock:
            if self._esp_ser is not None:
                try:
                    self._esp_ser.close()
                except Exception:
                    pass
                self._esp_ser = None
            self.esp32_connected = False
            self.esp32_last_rx_ts = None
            self._esp_connect_ts = None

    def _close_uno_safe(self) -> None:
        with self._lock:
            if self._uno_ser is not None:
                try:
                    if self._uno_ser.is_open:
                        self._uno_ser.write(b"FAN_OFF\n")
                        self._uno_ser.flush()
                except Exception:
                    pass
                try:
                    self._uno_ser.close()
                except Exception:
                    pass
                self._uno_ser = None
            self.uno_connected = False
            self.relay_commanded = False

    def _try_connect_ports(self, now: float) -> None:
        detected = identify_serial_ports(self.settings)
        self.ignored_ports = detected.ignored_ports

        # ESP32 CP210x
        if self._esp_ser is None or not self._esp_ser.is_open:
            if detected.esp32_port and (now - self._last_esp_reconnect) >= 2.0:
                self._last_esp_reconnect = now
                try:
                    ser = serial.Serial()
                    ser.port = detected.esp32_port
                    ser.baudrate = self.settings.esp32_baud_rate
                    ser.timeout = 0.25
                    # Avoid spurious auto-reset pulses when possible
                    ser.dtr = False
                    ser.rts = False
                    ser.open()
                    try:
                        ser.write(b"STATUS\n")
                        ser.flush()
                    except Exception:
                        pass
                    with self._lock:
                        self._esp_ser = ser
                        self.esp32_port = detected.esp32_port
                        self.esp32_hwid = detected.esp32_hwid
                        self.esp32_connected = True
                        self.esp32_error = None
                        self._esp_connect_ts = time.time()
                        self.esp32_last_rx_ts = None
                except Exception as exc:
                    self.esp32_connected = False
                    self.esp32_error = f"ESP32 open failed on {detected.esp32_port}: {exc}"
            elif not detected.esp32_port:
                self.esp32_port = None
                self.esp32_connected = False
                self.esp32_error = "ESP32 (CP210x VID_10C4&PID_EA60) not detected on USB."

        # Relay UNO (FTDI or Unified CH340 with safe read-only STATUS handshake)
        if self._uno_ser is None or not self._uno_ser.is_open:
            if detected.uno_port and (now - self._last_uno_reconnect) >= 2.0:
                self._last_uno_reconnect = now
                try:
                    ser = serial.Serial(detected.uno_port, self.settings.uno_relay_baud_rate, timeout=0.35)
                    if detected.uno_is_ch340:
                        time.sleep(1.8)
                        ser.reset_input_buffer()
                        verified = False
                        for attempt in range(2):
                            ser.write(b"STATUS\n")
                            ser.flush()
                            deadline = time.time() + 1.0
                            while time.time() < deadline:
                                raw = ser.readline()
                                if raw:
                                    parsed = parse_uno_feedback_line(raw.decode("utf-8", errors="replace"))
                                    if parsed:
                                        verified = True
                                        c_val = parsed.get("Contact", "NO_D2_FEEDBACK")
                                        self.relay_contact_state = (
                                            "COMMANDED_ONLY (No D2 Feedback)"
                                            if c_val == "NO_D2_FEEDBACK"
                                            else c_val
                                        )
                                        self.relay_feedback_mode = parsed.get("Feedback", "COMMANDED_ONLY")
                                        if "Polarity" in parsed:
                                            self.uno_firmware_polarity = parsed["Polarity"]
                                        break
                            if verified:
                                break
                        if not verified:
                            ser.close()
                            self.uno_port = None
                            self.uno_connected = False
                            self.uno_error = f"CH340 {detected.uno_port} did not answer STATUS handshake (kept passive)."
                            return
                    with self._lock:
                        self._uno_ser = ser
                        self.uno_port = detected.uno_port
                        self.uno_hwid = detected.uno_hwid
                        self.uno_connected = True
                        self.uno_error = None
                        self.uno_last_rx_ts = time.time()
                except Exception as exc:
                    self.uno_connected = False
                    self.uno_error = f"Relay UNO open failed on {detected.uno_port}: {exc}"
            elif not detected.uno_port:
                self.uno_port = None
                self.uno_connected = False
                self.uno_error = "Relay UNO not detected on USB."

    def _read_esp32_lines(self, now: float) -> None:
        ser = self._esp_ser
        if ser is None:
            return
        try:
            while ser.in_waiting > 0:
                raw = ser.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").strip()
                if line.startswith("@NOVA_JSON:"):
                    payload_str = line[len("@NOVA_JSON:"):].strip()
                    try:
                        data = json.loads(payload_str)
                    except json.JSONDecodeError:
                        with self._lock:
                            self.serial_error_count += 1
                        continue
                    with self._lock:
                        self.latest_esp32 = data
                        self.installed_board = str(data.get("board") or self.installed_board)
                        self.esp32_last_rx_ts = time.time()
                        self.esp32_connected = True
                        self.esp32_error = None
                        self.buzzer_verified = bool(data.get("buzzer_verified", False))
                        self.buzzer_on = bool(data.get("buzzer_on", False)) if self.buzzer_verified else False
                        self.buzzer_cmd = str(data.get("buzzer_cmd", self.buzzer_cmd))
                        self.buzzer_mode = str(data.get("buzzer_mode", "LOCKED_OFF" if self.buzzer_locked else "OFF"))
                        self.buzzer_silenced = bool(data.get("buzzer_silenced", False))
                        self.buzzer_timeout_rem_s = int(data.get("buzzer_timeout_rem_s", 0) or 0)
                        if "d5_on" in data:
                            self.d5_on = bool(data.get("d5_on", False))
                            self.d5_mode = str(data.get("d5_mode", "OFF"))
                            self.d5_auto = bool(data.get("d5_auto", True))
                            self.d5_silenced = bool(data.get("d5_silenced", False))
                            self.d5_timeout_rem_s = int(data.get("d5_timeout_rem_s", 0) or 0)
                        self._refresh_buzzer_reason()
                elif line.startswith("[ERR]"):
                    with self._lock:
                        self.last_esp32_cmd_error = line[:160]
                elif "Brownout detector" in line or "rst:0x" in line:
                    with self._lock:
                        self.last_reset_reason = line[:160]
                        if "Brownout" in line:
                            self.brownout_count += 1
                elif line.startswith("@BUZZER_ACK:"):
                    ack = json.loads(line[len("@BUZZER_ACK:"):].strip())
                    with self._lock:
                        self.esp32_last_rx_ts = time.time()
                        self.buzzer_verified = bool(ack.get("gpio_verified", False))
                        self.buzzer_on = bool(ack.get("gpio_energized", False)) if self.buzzer_verified else False
                        self.buzzer_cmd = str(ack.get("buzzer_cmd", self.buzzer_cmd))
                        self.buzzer_mode = str(ack.get("buzzer_mode", self.buzzer_mode))
                        self.buzzer_silenced = bool(ack.get("silenced", self.buzzer_silenced))
                        self.buzzer_timeout_rem_s = int(ack.get("timeout_rem_s", 0) or 0)
                        self._refresh_buzzer_reason()
        except Exception as exc:
            self.esp32_error = f"ESP32 serial read error: {exc}"
            self._close_esp32()

        # Detect silent timeout if ESP32 stops streaming for > 12s & force reconnect cleanly
        ref_ts = self.esp32_last_rx_ts if self.esp32_last_rx_ts is not None else self._esp_connect_ts
        if self.esp32_connected and ref_ts is not None:
            age_s = now - ref_ts
            if age_s > 12.0:
                self.esp32_error = "ESP32 telemetry lost (>12s); closing port for auto-reconnect."
                self._close_esp32()
            elif age_s > 8.0 and self.esp32_last_rx_ts is not None:
                self.esp32_error = "ESP32 telemetry stalled (>8s without @NOVA_JSON)"

    def _read_uno_lines(self) -> None:
        ser = self._uno_ser
        if ser is None:
            return
        try:
            while ser.in_waiting > 0:
                raw = ser.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").strip()
                parsed = parse_uno_feedback_line(line)
                if parsed:
                    with self._lock:
                        self.uno_last_rx_ts = time.time()
                        fb_mode = parsed.get("Feedback")
                        if fb_mode:
                            self.relay_feedback_mode = fb_mode
                        if "Contact" in parsed:
                            c_val = parsed["Contact"]
                            self.relay_contact_state = (
                                "COMMANDED_ONLY (No D2 Feedback)"
                                if c_val == "NO_D2_FEEDBACK"
                                else c_val
                            )
                        if "Commanded" in parsed:
                            self.relay_commanded = parsed["Commanded"] == "ON"
                        if "Polarity" in parsed:
                            self.uno_firmware_polarity = parsed["Polarity"]
        except Exception as exc:
            self.uno_error = f"Relay UNO serial read error: {exc}"
            self._close_uno_safe()

        if self.uno_connected and self.uno_last_rx_ts is not None:
            if (time.time() - self.uno_last_rx_ts) > 12.0:
                self.uno_error = "Relay UNO silent (>12s); reconnecting automatically."
                self._close_uno_safe()

    def _refresh_buzzer_reason(self) -> None:
        if not self.esp32_connected:
            self.buzzer_reason = "ESP32_DISCONNECTED"
        elif self.buzzer_locked:
            self.buzzer_reason = "BACKEND_COMPATIBILITY_LOCK"
        elif not self.buzzer_verified:
            self.buzzer_reason = "FIRMWARE_GPIO25_UNVERIFIED"
        elif self.buzzer_silenced:
            self.buzzer_reason = "SILENCED"
        elif self.buzzer_on:
            self.buzzer_reason = "PHYSICAL_PIN_ACTIVE"
        else:
            self.buzzer_reason = "READY"

    def set_buzzer_lock(self, locked: bool) -> None:
        self.buzzer_locked = bool(locked)
        if self.buzzer_locked:
            self.buzzer_on = False
            self.buzzer_cmd = "OFF"
            self.buzzer_mode = "LOCKED_OFF"
            self.buzzer_timeout_rem_s = 0
            with self._lock:
                if self._esp_ser is not None and self._esp_ser.is_open:
                    try:
                        self._esp_ser.write(b"BUZZER_OFF\n")
                        self._esp_ser.flush()
                    except Exception:
                        pass
        self._refresh_buzzer_reason()

    def control_buzzer(self, action: str) -> None:
        act = action.strip().lower()
        cmd_map = {
            "off": "BUZZER_OFF",
            "silence": "BUZZER_SILENCE",
            "on": "BUZZER_ON",
            "beep3": "BUZZER_BEEP3",
            "test": "BUZZER_BEEP3",
        }
        if act not in cmd_map:
            raise ValueError(f"Unsupported buzzer action '{action}'.")
        if act in ("on", "beep3", "test") and self.buzzer_locked:
            raise ValueError(
                "Buzzer GPIO25 is electrically locked until 5V buzzer current or driver compatibility is confirmed."
            )
        if self._esp_ser is None or not self._esp_ser.is_open:
            if act in ("off", "silence"):
                self.buzzer_on = False
                self.buzzer_cmd = "SILENCED" if act == "silence" else "OFF"
                self.buzzer_silenced = act == "silence"
                self.buzzer_mode = "SILENCED" if self.buzzer_silenced else "OFF"
                self.buzzer_timeout_rem_s = 0
                self._refresh_buzzer_reason()
                return
            raise ConnectionError("ESP32 serial port is disconnected.")

        with self._lock:
            self._esp_ser.write((cmd_map[act] + "\n").encode("ascii"))
            self._esp_ser.flush()
        if act == "off":
            self.buzzer_on = False
            self.buzzer_cmd = "OFF"
            self.buzzer_silenced = False
            self.buzzer_mode = "LOCKED_OFF" if (self.buzzer_locked or not self.buzzer_verified) else "OFF"
            self.buzzer_timeout_rem_s = 0
        elif act == "silence":
            self.buzzer_on = False
            self.buzzer_cmd = "SILENCED"
            self.buzzer_silenced = True
            self.buzzer_mode = "SILENCED" if self.buzzer_verified else "LOCKED_OFF"
            self.buzzer_timeout_rem_s = 0
        elif act == "on":
            self.buzzer_cmd = "ON"
            self.buzzer_silenced = False
            self.buzzer_on = bool(self.buzzer_verified)
            self.buzzer_mode = "ON" if self.buzzer_verified else "LOCKED_OFF"
            self.buzzer_timeout_rem_s = 15
        else:
            self.buzzer_cmd = "BEEP3"
            self.buzzer_silenced = False
            self.buzzer_on = bool(self.buzzer_verified)
            self.buzzer_mode = "BEEP3" if self.buzzer_verified else "LOCKED_OFF"
            self.buzzer_timeout_rem_s = 1
        self._refresh_buzzer_reason()

    def set_actuator_lock(self, locked: bool) -> None:
        self.actuator_locked = bool(locked)
        if self.actuator_locked:
            self.manual_fan_on = False
            self.relay_commanded = False
            self._fan_auto_on_since = None
            self.relay_reason = "ACTUATOR_SAFETY_LOCKED"
            with self._lock:
                if self._uno_ser is not None and self._uno_ser.is_open:
                    try:
                        self._uno_ser.write(b"FAN_OFF\n")
                        self._uno_ser.flush()
                    except Exception:
                        pass

    def set_fan_auto_mode(self, enabled: bool) -> None:
        self.fan_auto_mode = bool(enabled)
        if self.fan_auto_mode:
            self._last_uno_heartbeat = 0.0
        elif self.actuator_locked:
            self.manual_fan_on = False

    def set_manual_fan(self, on: bool) -> None:
        if self.actuator_locked:
            raise ValueError("Actuator safety lock active (DRY TEST / wiring not yet confirmed).")
        if not self.uno_connected or self._uno_ser is None or not self._uno_ser.is_open:
            raise ConnectionError("Relay UNO serial port is disconnected.")
        self.fan_auto_mode = False
        self.manual_fan_on = bool(on)
        cmd = "FAN_ON" if self.manual_fan_on else "FAN_OFF"
        with self._lock:
            self._uno_ser.write((cmd + "\n").encode("ascii"))
            self._uno_ser.flush()
        self.relay_commanded = self.manual_fan_on
        if not self.manual_fan_on:
            self._fan_auto_on_since = None
        elif self._fan_auto_on_since is None:
            self._fan_auto_on_since = time.time()
        self.relay_reason = "MANUAL_FAN_ON" if self.manual_fan_on else "MANUAL_FAN_OFF"
        self._last_uno_heartbeat = time.time()

    def _compute_uno_auto_decision(self, now: float, temp_c: Any, dht_ok: bool, age: float | None) -> tuple[bool, str]:
        red_mode = str(self.latest_esp32.get("red_led_mode") or "AUTO").upper()
        esp_led_color = str(self.latest_esp32.get("led_color") or "").upper()
        red_blinking = (esp_led_color == "RED" and red_mode == "AUTO") or red_mode == "BLINK"
        mq_alert = bool(self.latest_esp32.get("mq_alert", False))
        mq2_alert = bool(self.latest_esp32.get("mq2_alert", False))
        emergency_now = self._host_emergency or red_blinking or mq2_alert or mq_alert
        if self.settings.fan_emergency_only and emergency_now:
            self._last_emergency_ts = now
        if self.settings.fan_emergency_only:
            prev_dur = (
                (now - self._last_emergency_ts)
                if (self.relay_commanded and self._last_emergency_ts is not None)
                else None
            )
        else:
            prev_dur = (
                (now - self._fan_auto_on_since)
                if (self.relay_commanded and self._fan_auto_on_since is not None)
                else None
            )
        desired_on, reason = evaluate_relay_hysteresis(
            temp_c=temp_c,
            dht_ok=dht_ok,
            telemetry_age_s=age if self.esp32_connected else None,
            prev_commanded_on=self.relay_commanded,
            high_thresh_c=30.0,
            low_thresh_c=28.0,
            mq_alert=mq_alert,
            prev_on_duration_s=prev_dur,
            min_on_seconds=self.min_fan_run_seconds,
            emergency_active=self._host_emergency,
            red_blinking=red_blinking,
            mq2_alert=mq2_alert,
            emergency_only=self.settings.fan_emergency_only,
        )
        if desired_on and self._fan_auto_on_since is None:
            self._fan_auto_on_since = now
        elif not desired_on:
            self._fan_auto_on_since = None
            self._last_emergency_ts = None
        return desired_on, reason

    def _drive_uno_relay_dry_test(self, now: float) -> None:
        ser = self._uno_ser
        if ser is None or not ser.is_open:
            self.relay_commanded = False
            self.relay_contact_state = "COMMANDED_ONLY (UNO Offline)"
            self.relay_reason = "UNO_DISCONNECTED"
            return

        age = (now - self.esp32_last_rx_ts) if self.esp32_last_rx_ts is not None else None
        dht_ok = bool(self.latest_esp32.get("dht_ok", False))
        temp_c = self.latest_esp32.get("temp_c")

        if self.actuator_locked:
            desired_on, reason = False, "ACTUATOR_SAFETY_LOCKED"
            self._fan_auto_on_since = None
            self._last_emergency_ts = None
        elif not self.fan_auto_mode:
            desired_on = self.manual_fan_on
            reason = "MANUAL_FAN_ON" if desired_on else "MANUAL_FAN_OFF"
        else:
            desired_on, reason = self._compute_uno_auto_decision(now, temp_c, dht_ok, age)

        prev_on = self.relay_commanded
        self.relay_reason = reason
        # Send immediately on state transitions (e.g., smoke emergency ON or purge complete OFF);
        # otherwise throttle periodic UNO watchdog keepalive heartbeats to every 2 seconds.
        if desired_on == prev_on and (now - self._last_uno_heartbeat) < 2.0:
            return
        self._last_uno_heartbeat = now
        cmd = "FAN_ON" if desired_on else "FAN_OFF"

        try:
            with self._lock:
                ser.write((cmd + "\n").encode("ascii"))
                ser.flush()
            self.relay_commanded = desired_on
            if prev_on != desired_on and self.db is not None:
                self.db.log_device_action(
                    actor="fan_relay_controller",
                    device="fan_relay_d7",
                    command=cmd,
                    mode="hardware",
                    success=True,
                    detail=f"Commanded state (no D2 feedback): reason={reason}, temp_c={temp_c}",
                )
        except Exception as exc:
            self.uno_error = f"Relay UNO write failed: {exc}"
            self._close_uno_safe()

    def esp32_supports_phase30_controls(self) -> bool:
        """Return False when live ESP32 telemetry explicitly reports pre-Phase-30 firmware lacking independent LEDs."""
        if not self.latest_esp32:
            return True
        if "green_led_on" in self.latest_esp32 or str(self.installed_board).startswith("jarvis-esp32-v3"):
            return True
        return False

    def send_esp32_command(self, cmd: str) -> bool:
        c = cmd.strip().upper()
        phase30_only_prefixes = (
            "LED_GREEN_",
            "LED_RED_",
            "LED_YELLOW_BLINK",
            "LED_YELLOW_TEST",
            "LED_ALL_",
            "LED_TEST_SEQUENCE",
            "OLED_PREV",
            "D5_BEEP1",
            "D5_AUTO",
        )
        with self._lock:
            if self._esp_ser is None or not self._esp_ser.is_open:
                raise ConnectionError("ESP32 serial port is not connected.")
            if c.startswith(phase30_only_prefixes) and not self.esp32_supports_phase30_controls():
                raise RuntimeError(
                    f"Firmware command unsupported ({c}) on flashed '{self.installed_board or 'pre-Phase-30'}' ESP32. Confirm upload of updated COM4 firmware."
                )
            self._esp_ser.write((c + "\n").encode("ascii"))
            self._esp_ser.flush()
            return True

    def set_oled(self, action: str) -> bool:
        """Send allowlisted OLED control commands (OLED_ON/OFF/PREV/NEXT/AUTO/PAGE_0..4)."""
        allowed = {
            "OLED_ON", "OLED_OFF", "OLED_PREV", "OLED_NEXT", "OLED_AUTO",
            "OLED_PAGE_0", "OLED_PAGE_1", "OLED_PAGE_2", "OLED_PAGE_3", "OLED_PAGE_4",
        }
        cmd = action.strip().upper()
        if cmd not in allowed:
            raise ValueError(f"Unsupported OLED command '{action}'.")
        return self.send_esp32_command(cmd)

    def update_host_sync_state(self, emergency_active: bool, jarvis_status: str) -> None:
        self._host_emergency = bool(emergency_active)
        self._host_jarvis_status = str(jarvis_status or "STANDBY").strip().upper()[:16] or "STANDBY"

    def _sync_host_to_esp32(self, now: float) -> None:
        sync_tuple = (
            bool(self.relay_commanded),
            bool(self.actuator_locked),
            bool(self.uno_connected),
            bool(self._host_emergency),
            self._host_jarvis_status,
        )
        if sync_tuple == self._last_sent_host_sync and (now - self._last_host_sync_ts) < 2.0:
            return
        ser = self._esp_ser
        if ser is None or not ser.is_open:
            return
        self._last_host_sync_ts = now
        self._last_sent_host_sync = sync_tuple
        line = (
            f"HOST_SYNC:{1 if self.relay_commanded else 0},"
            f"{1 if self.actuator_locked else 0},"
            f"{1 if self.uno_connected else 0},"
            f"{1 if self._host_emergency else 0},"
            f"{self._host_jarvis_status}\n"
        )
        try:
            with self._lock:
                if self._esp_ser is not None and self._esp_ser.is_open:
                    self._esp_ser.write(line.encode("ascii", errors="ignore"))
                    self._esp_ser.flush()
        except Exception:
            pass

    def set_led_color(self, action: str) -> bool:
        """Send allowlisted tri-color LED commands (independent green/yellow/red/all/blink/test/sequence or legacy)."""
        allowed = {
            "LED_GREEN_ON", "LED_GREEN_OFF", "LED_GREEN_AUTO", "LED_GREEN_BLINK", "LED_GREEN_TEST",
            "LED_YELLOW_ON", "LED_YELLOW_OFF", "LED_YELLOW_AUTO", "LED_YELLOW_BLINK", "LED_YELLOW_TEST",
            "LED_RED_ON", "LED_RED_OFF", "LED_RED_AUTO", "LED_RED_BLINK", "LED_RED_TEST",
            "LED_ALL_ON", "LED_ALL_OFF", "LED_ALL_AUTO", "LED_TEST_SEQUENCE",
            "LED_GREEN", "LED_YELLOW", "LED_RED", "LED_AUTO",
            "LED_TEST_GREEN", "LED_TEST_YELLOW", "LED_TEST_RED",
        }
        cmd = action.strip().upper()
        if cmd not in allowed:
            raise ValueError(f"Unsupported LED command '{action}'.")
        return self.send_esp32_command(cmd)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            now = time.time()
            self._try_connect_ports(now)
            self._read_esp32_lines(now)
            self._read_uno_lines()
            self._drive_uno_relay_dry_test(now)
            self._sync_host_to_esp32(now)
            time.sleep(0.15)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            age = (time.time() - self.esp32_last_rx_ts) if self.esp32_last_rx_ts else None
            fresh = self.esp32_connected and age is not None and age <= 6.0
            return {
                "esp32_connected": fresh,
                "esp32_port": self.esp32_port,
                "esp32_hwid": self.esp32_hwid,
                "esp32_error": self.esp32_error,
                "telemetry_age_s": round(age, 1) if age is not None else None,
                "latest_esp32": dict(self.latest_esp32) if fresh else {},
                "uno_connected": self.uno_connected,
                "uno_port": self.uno_port,
                "uno_hwid": self.uno_hwid,
                "uno_error": self.uno_error,
                "actuator_locked": self.actuator_locked,
                "fan_auto_mode": self.fan_auto_mode,
                "relay_feedback_mode": self.relay_feedback_mode,
                "relay_commanded": self.relay_commanded,
                "relay_contact_state": self.relay_contact_state,
                "relay_reason": self.relay_reason,
                "relay_dry_test": self.actuator_locked,
                "physical_fan_running": False,
                "buzzer_locked": self.buzzer_locked,
                "buzzer_on": self.buzzer_on,
                "buzzer_cmd": self.buzzer_cmd,
                "buzzer_mode": self.buzzer_mode,
                "buzzer_silenced": self.buzzer_silenced,
                "buzzer_verified": self.buzzer_verified,
                "buzzer_timeout_rem_s": self.buzzer_timeout_rem_s,
                "buzzer_reason": self.buzzer_reason,
                "ignored_ports": list(self.ignored_ports),
                "installed_board": self.installed_board,
                "esp32_phase30_ready": self.esp32_supports_phase30_controls(),
                "d5_on": self.d5_on,
                "d5_mode": self.d5_mode,
                "d5_auto": self.d5_auto,
                "d5_silenced": self.d5_silenced,
                "d5_timeout_rem_s": self.d5_timeout_rem_s,
                "last_esp32_cmd_error": self.last_esp32_cmd_error,
                "uno_firmware_polarity": self.uno_firmware_polarity,
                "serial_error_count": self.serial_error_count,
                "brownout_count": self.brownout_count,
                "last_reset_reason": self.last_reset_reason,
            }
