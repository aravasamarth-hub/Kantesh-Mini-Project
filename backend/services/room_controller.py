"""Room Controller separating SIMULATION MODE and HARDWARE MODE strictly."""

import logging
import math
import random
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, Literal

import httpx

from backend.automation.engine import AutomationEngine
from backend.config import Settings
from backend.database.db import Database, utc_now_iso
from backend.services.laptop_buzzer import LaptopBuzzerService
from backend.services.sensor_validator import validate_sensor_payload
from backend.services.serial_bridge import SerialBridge
from voice_assistant.emergency_manager import EmergencyManager
from voice_assistant.notification_service import TelegramNotificationService
from voice_assistant.report_generator import (
    current_5min_bucket,
    generate_5min_report,
    get_ist_now,
    next_5min_slot_iso,
)

log = logging.getLogger("smartroom.controller")

_MODE_SIM = "simulation"
_MODE_HW = "hardware"
_TRANSPORT_SERIAL = "serial"
_ESP32_DISCONN_CODE = "ESP32_DISCONNECTED"
_ERR_ESP32_DISCONN = "Cannot control hardware: ESP32 is disconnected."
_LED_LIGHT_CMD = {"on": "LIGHT_ON", "off": "LIGHT_OFF", "auto": "LIGHT_AUTO"}
_ALL_CHANNELS = ("green", "yellow", "red")
_DEFAULT_DEV_KEYS = ("light", "fan", "buzzer")
_MODE_MANUAL = "MANUAL"
_MODE_BLINK = "BLINK"
_MODE_NOT_CONN = "NOT_CONNECTED"


class RoomController:
    """
    Coordinates sensor ingestion (Serial Bridge or ESP32 HTTP), simulation physics,
    and safe hardware control. Never silently falls back from hardware to simulation.
    """

    def __init__(self, settings: Settings, db: Database, clock: Callable[[], float] | None = None) -> None:
        self.settings = settings
        self.db = db
        self.automation = AutomationEngine(
            min_fan_run_seconds=15.0,
            emergency_only=settings.fan_emergency_only,
            critical_temp_c=settings.critical_temp_c,
        )
        self.mode: Literal["simulation", "hardware"] = settings.smartroom_mode
        self.serial_bridge = SerialBridge(settings, db=db)
        self._clock: Callable[[], float] = clock or time.monotonic
        self._ws_loop: Any = None
        self._ws_broadcast: Any = None
        self.laptop_buzzer = LaptopBuzzerService(
            clock=self._clock,
            on_change=self._notify_ws_state,
            mute_audio=(self.mode == "hardware"),
        )
        self.notifier = TelegramNotificationService(settings, db)
        self.emergency = EmergencyManager(settings, db, self.notifier, clock=self._clock)
        self._report_lock = threading.Lock()
        self._scheduled_actions: dict[str, tuple[float, bool]] = {}

        self._tick_count: int = 0
        self._last_persist_ts: float = 0.0
        self._d5_last_burst_ts: float = 0.0
        self._spike_beeped: bool = False
        self._sim_gas_spike: float = 0.0
        self._sim_fault_sensor: str | None = None
        self._sim_motion_until: float = 0.0
        self._sim_sound_pulse: bool = False
        self._led_mode: dict[str, str] = {"green": "AUTO", "yellow": "AUTO", "red": "AUTO"}
        self._led_manual: dict[str, bool] = {"green": True, "yellow": False, "red": False}
        self._led_cmd_lock_until: dict[str, float] = {"green": 0.0, "yellow": 0.0, "red": 0.0}
        self._led_test_restore: dict[str, tuple[float, str, bool]] = {}
        self._state_seq: int = 1
        self._oled_cmd_lock_until: float = 0.0

        self.state: dict[str, Any] = {
            "mode": self.mode,
            "is_simulated": self.mode == "simulation",
            "hardware_transport": settings.hardware_transport,
            "esp32_connected": False,
            "esp32_port": None,
            "hardware_error": None,
            "esp32_base_url": settings.esp32_base_url,
            "uno_connected": False,
            "uno_port": None,
            "uno_error": None,
            "ignored_ports": [],
            "last_update": utc_now_iso(),
            "temperature_c": 27.4 if self.mode == "simulation" else None,
            "humidity_pct": 54.0 if self.mode == "simulation" else None,
            "gas_raw": 620 if self.mode == "simulation" else None,
            "gas_relative_pct": 15.1 if self.mode == "simulation" else None,
            "mq_mv": 410 if self.mode == "simulation" else None,
            "mq_diag": "SIMULATED_UNCAL" if self.mode == "simulation" else "NO_DATA",
            "mq2_raw": None,
            "mq2_relative_pct": None,
            "mq2_diag": "NOT_CONNECTED",
            "led_color": "GREEN" if self.mode == "simulation" else "OFFLINE",
            "green_led_on": self.mode == _MODE_SIM,
            "yellow_led_on": False,
            "red_led_on": False,
            "green_led_mode": "AUTO",
            "yellow_led_mode": "AUTO",
            "red_led_mode": "AUTO",
            "led_manual_test": False,
            "oled_on": True,
            "oled_auto": True,
            "oled_page": 0,
            "buzzer_auto": True,
            "operating_mode": "AUTOMATIC",
            "esp32_phase30_ready": True,
            "legacy_gpio25_verified": False,
            "buzzer_d5_verified": True,
            "location_id": settings.location_id,
            "emergency_active": False,
            "emergency_reason": "",
            "emergency_acknowledged": False,
            "pm25_ugm3": None,
            "co2_ppm": None,
            "motion_detected": False,
            "pir_ready": self.mode == _MODE_SIM,
            "warmup_rem_s": 0,
            "sound_detected": False,
            "fan_on": False,
            "fan_auto": True,
            "actuator_locked": not settings.allow_relay_activation,
            "light_on": False,
            "light_auto": True,
            "auto_off_rem_s": 0,
            "light_timer_rem_s": 0,
            "fan_timer_rem_s": 0,
            "buzzer_on": False,
            "buzzer_cmd": "OFF",
            "buzzer_locked": False,
            "buzzer_mode": "OFF",
            "buzzer_silenced": False,
            "buzzer_verified": True,
            "buzzer_output_device": "Laptop Speaker",
            "buzzer_timeout_rem_s": 0,
            "buzzer_reason": "Laptop Speaker ready (winsound)",
            "mq_alert": False,
            "auto_mode": True,
            "relay_commanded": False,
            "relay_feedback_mode": "COMMANDED_ONLY",
            "relay_contact_state": "OPEN" if self.mode == "simulation" else "COMMANDED_ONLY (No D2 Feedback)",
            "relay_reason": "SIMULATION" if self.mode == "simulation" else "ACTUATOR_SAFETY_LOCKED",
            "relay_dry_test": not settings.allow_relay_activation,
            "physical_fan_running": False,
            "sensor_health": {},
            "limitations_note": (
                "MQ-135 provides uncalibrated raw ADC and mV readings only "
                "(no fabricated AQI, CO2, or ppm). Relay is in DRY TEST mode with no 12V fan attached."
            ),
        }

    def attach_ws_notifier(self, loop: Any, broadcast_fn: Any) -> None:
        self._ws_loop = loop
        self._ws_broadcast = broadcast_fn

    def _notify_ws_state(self) -> None:
        if self._ws_loop is None or self._ws_broadcast is None or self._ws_loop.is_closed():
            return
        import asyncio

        payload = {"type": "state", "data": self.get_public_state()}
        coro = self._ws_broadcast(payload)
        try:
            asyncio.run_coroutine_threadsafe(coro, self._ws_loop)
        except Exception:
            coro.close()

    def start_hardware_bridge(self) -> None:
        if self.mode == "hardware" and self.settings.hardware_transport == "serial":
            self.serial_bridge.start()

    def stop_hardware_bridge(self) -> None:
        self.laptop_buzzer.stop(silenced=False)
        self.serial_bridge.stop()

    def switch_mode(self, new_mode: Literal["simulation", "hardware"], actor: str) -> dict[str, Any]:
        self.mode = new_mode
        self.state["mode"] = new_mode
        self.state["is_simulated"] = new_mode == "simulation"
        self.state["hardware_error"] = None
        self.laptop_buzzer.mute_audio = (new_mode == "hardware")
        if new_mode == "hardware":
            # Clear simulated values & pending scheduled actions so old actuator state never replays
            self._scheduled_actions.clear()
            self.state["esp32_connected"] = False
            self.state["temperature_c"] = None
            self.state["humidity_pct"] = None
            self.state["gas_raw"] = None
            self.state["gas_relative_pct"] = None
            self.state["mq_mv"] = None
            self.state["mq_diag"] = "WAITING_ESP32"
            self.state["mq2_raw"] = None
            self.state["mq2_relative_pct"] = None
            self.state["mq2_diag"] = "WAITING_ESP32"
            self.state["led_color"] = "OFFLINE"
            self.state["green_led_on"] = False
            self.state["yellow_led_on"] = False
            self.state["red_led_on"] = False
            self.state["led_manual_test"] = False
            self.state["motion_detected"] = False
            self.state["pir_ready"] = False
            self.state["warmup_rem_s"] = 0
            self.state["sound_detected"] = False
            self.state["relay_commanded"] = False
            self.state["relay_contact_state"] = "UNKNOWN"
            if self.settings.hardware_transport == "serial":
                self.serial_bridge.start()
        else:
            self.serial_bridge.stop()
            self.state["uno_connected"] = False
            self.state["uno_port"] = None
            self.state["esp32_port"] = None
            self.state["relay_reason"] = "SIMULATION"
        self.db.log_device_action(
            actor=actor,
            device="system_mode",
            command=new_mode,
            mode=new_mode,
            success=True,
            detail=f"Switched operating mode to {new_mode}",
        )
        return self.get_public_state()

    def _send_esp32_cmd_safe(self, cmd: str) -> None:
        if (
            self.mode != _MODE_HW
            or not self.state.get("esp32_connected")
            or self.settings.hardware_transport != _TRANSPORT_SERIAL
        ):
            return
        try:
            self.serial_bridge.send_esp32_command(cmd)
        except Exception as exc:
            log.debug("ESP32 command '%s' failed cleanly: %s", cmd, exc)

    def trigger_simulation_event(self, event: str) -> dict[str, Any]:
        if self.mode != _MODE_SIM:
            raise ValueError("Simulation triggers are disabled in HARDWARE MODE.")
        now = time.time()
        actions: dict[str, Callable[[], None]] = {
            "gas_spike": lambda: setattr(self, "_sim_gas_spike", 2200.0),
            "clear_gas": lambda: setattr(self, "_sim_gas_spike", 0.0),
            "motion": lambda: setattr(self, "_sim_motion_until", now + 10.0),
            "clap": lambda: setattr(self, "_sim_sound_pulse", True),
            "fault_dht": lambda: setattr(self, "_sim_fault_sensor", "dht"),
            "clear_faults": lambda: setattr(self, "_sim_fault_sensor", None),
        }
        if event == "reset":
            self._sim_gas_spike = 0.0
            self._sim_fault_sensor = None
            self._sim_motion_until = 0.0
            self._sim_sound_pulse = False
        elif event in actions:
            actions[event]()
        else:
            raise ValueError(f"Unknown simulation event: {event}")
        return {"event": event, "status": "applied"}

    def _prepare_sim_step_payload(self, now: float) -> dict[str, Any]:
        raw_payload = self._generate_simulation_sample(now)
        self.state.update(
            {
                "esp32_connected": False,
                "esp32_port": None,
                "uno_connected": False,
                "uno_port": None,
                "hardware_error": None,
                "mq_mv": int(round((raw_payload["gas_raw"] / 4095.0) * 3100.0)),
                "mq_diag": "SIMULATED_UNCAL",
                "pir_ready": True,
                "warmup_rem_s": 0,
                "light_auto": bool(self.state["auto_mode"]),
                "auto_off_rem_s": 0,
                "relay_dry_test": True,
                "physical_fan_running": False,
            }
        )
        return raw_payload

    def _evaluate_step_warning_flag(
        self,
        validated: dict[str, Any],
        em_snap: dict[str, Any],
        rules: dict[str, Any],
    ) -> bool:
        if em_snap.get("emergency_active") or self.state.get("mq_alert") or self.state.get("mq2_alert"):
            return True
        if self.mode == _MODE_HW and self.settings.hardware_transport == _TRANSPORT_SERIAL:
            if not self.state.get("esp32_connected"):
                return False
            return any(not info.get("ok", True) for info in validated["sensor_health"].values())
        return (
            self.automation.evaluate_led_mode(
                self.state,
                rules,
                critical_temp_c=self.settings.critical_temp_c,
                mq2_alert_pct=self.settings.mq2_alert_pct,
            )
            == "RED"
        )

    def _sync_step_buzzer(self, em_snap: dict[str, Any]) -> None:
        spike_active = bool(self.state.get("mq_alert") or self.state.get("mq2_alert"))
        self._spike_beeped = spike_active
        red_alarm = bool(
            em_snap.get("emergency_active")
            or spike_active
            or (
                bool(self.state.get("red_led_on"))
                and str(self.state.get("red_led_mode") or "AUTO").upper() == "AUTO"
            )
        )
        if red_alarm and not em_snap.get("emergency_acknowledged") and not self.laptop_buzzer.silenced:
            if not self.laptop_buzzer.active:
                self.laptop_buzzer.start_continuous(source="emergency")
        elif not red_alarm and self.laptop_buzzer.source in ("emergency", "spike"):
            self.laptop_buzzer.stop(silenced=False)

    def _sync_step_led_and_buzzer(
        self,
        validated: dict[str, Any],
        em_snap: dict[str, Any],
        rules: dict[str, Any],
    ) -> None:
        has_warning_or_spike = self._evaluate_step_warning_flag(validated, em_snap, rules)
        is_serial_hw = self.mode == _MODE_HW and self.settings.hardware_transport == _TRANSPORT_SERIAL
        if is_serial_hw:
            snap_esp = self.serial_bridge.snapshot().get("latest_esp32", {})
            assistant_status = str(
                self.state.get("assistant_status")
                or (self.state.get("session") or {}).get("status")
                or "STANDBY"
            )
            self.serial_bridge.update_host_sync_state(has_warning_or_spike, assistant_status)
            self._sync_tri_led_state(has_warning_or_spike, snap_esp)
        else:
            self._sync_tri_led_state(has_warning_or_spike, None)
        self._sync_step_buzzer(em_snap)

    def _apply_step_automation(self, rules: dict[str, Any], now: float) -> None:
        if self.mode != _MODE_SIM and not self.state["esp32_connected"]:
            err_detail = self.state.get("hardware_error") or "ESP32 unreachable. Hardware readings paused."
            self.db.create_alert("error", _ESP32_DISCONN_CODE, err_detail, deduplicate_unacked=True)
            return

        decision = self.automation.evaluate(self.state, rules, now, datetime.now())
        for severity, code, msg in decision["alerts"]:
            self.db.create_alert(severity, code, msg, deduplicate_unacked=True)
        if self.mode != _MODE_SIM:
            return
        if decision["fan_on"] is not None:
            self.state["fan_on"] = decision["fan_on"]
            self.state["relay_commanded"] = decision["fan_on"]
            self.state["relay_contact_state"] = "CLOSED" if decision["fan_on"] else "OPEN"
        if decision["light_on"] is not None:
            self.state["light_on"] = decision["light_on"]
        if decision["buzzer_on"] and not self.laptop_buzzer.active:
            self.laptop_buzzer.start_continuous(source="auto_gas")
        elif not decision["buzzer_on"] and self.laptop_buzzer.source == "auto_gas":
            self.laptop_buzzer.stop(silenced=self.laptop_buzzer.silenced)

    async def step(self) -> dict[str, Any]:
        """Advance one cycle: fetch hardware or step simulation, validate, run automation."""
        self._tick_count += 1
        now = time.time()

        if self.mode == _MODE_SIM:
            raw_payload = self._prepare_sim_step_payload(now)
        elif self.settings.hardware_transport == _TRANSPORT_SERIAL:
            raw_payload = self._poll_serial_hardware()
        else:
            raw_payload = await self._poll_esp32_hardware()

        validated = validate_sensor_payload(raw_payload)
        self.state.update(
            {
                "mode": self.mode,
                "is_simulated": self.mode == _MODE_SIM,
                "last_update": utc_now_iso(),
                "temperature_c": validated["temperature_c"],
                "humidity_pct": validated["humidity_pct"],
                "gas_raw": validated["gas_raw"],
                "gas_relative_pct": validated["gas_relative_pct"],
                "mq2_raw": validated.get("mq2_raw"),
                "mq2_relative_pct": validated.get("mq2_relative_pct"),
                "pm25_ugm3": validated["pm25_ugm3"],
                "co2_ppm": validated["co2_ppm"],
                "motion_detected": validated["motion_detected"],
                "sound_detected": validated["sound_detected"],
                "sensor_health": validated["sensor_health"],
            }
        )

        rules = self.db.get_rules()
        mq2_diag = str(self.state.get("mq2_diag") or _MODE_NOT_CONN)
        if self.mode == _MODE_HW and mq2_diag in ("PERSISTENT_ZERO", "SATURATED"):
            validated["sensor_health"]["mq2_gas"] = {
                "ok": False,
                "reason": f"MQ-2 diagnostic status: {mq2_diag} (check GPIO35 10k/10k divider and 5V heater power)",
            }
            if mq2_diag == "SATURATED":
                validated["mq2_relative_pct"] = None
        em_snap = self.emergency.evaluate_state(self.state, rules)
        self.state.update(em_snap)
        self._sync_step_led_and_buzzer(validated, em_snap, rules)

        self.db.upsert_location(
            self.settings.location_id,
            self.settings.location_label,
            self.settings.location_label,
            self.settings.hardware_transport,
            bool(self.state["esp32_connected"] or self.mode == _MODE_SIM),
            node_type="simulated" if self.mode == _MODE_SIM else _MODE_HW,
            emergency_active=bool(em_snap.get("emergency_active")),
            emergency_reason=str(em_snap.get("emergency_reason") or ""),
            latest_snapshot={
                "temperature_c": self.state.get("temperature_c"),
                "humidity_pct": self.state.get("humidity_pct"),
                "gas_raw": self.state.get("gas_raw"),
                "mq2_raw": self.state.get("mq2_raw"),
                "led_color": self.state.get("led_color"),
                "is_simulated": self.mode == _MODE_SIM,
                "timestamp": self.state.get("last_update"),
            },
        )
        self._apply_step_automation(rules, now)

        if (now - self._last_persist_ts) >= 4.0:
            self._last_persist_ts = now
            if self.mode == _MODE_SIM or self.state["esp32_connected"]:
                self.db.insert_reading(self.state)

        await self.tick_timers()
        return self.get_public_state()

    def schedule_device_timer(
        self,
        device: Literal["light", "fan"],
        delay_seconds: int,
        target_state: bool,
        actor: str = "voice",
    ) -> dict[str, Any]:
        """Schedule a non-blocking timed action for light or fan (e.g. off after 300s/600s)."""
        if device not in ("light", "fan"):
            raise ValueError(f"Timed actions supported only for light/fan, got '{device}'.")
        delay = max(1, int(delay_seconds))
        self._scheduled_actions[device] = (self._clock() + delay, bool(target_state))
        self.state[f"{device}_timer_rem_s"] = delay
        self.db.log_device_action(
            actor=actor,
            device=f"{device}_timer",
            command=f"{'on' if target_state else 'off'}_in_{delay}s",
            mode=self.mode,
            success=True,
            detail=f"Scheduled {device} -> {'ON' if target_state else 'OFF'} after {delay}s",
        )
        return self.get_public_state()

    def clear_device_timer(self, device: str) -> None:
        self._scheduled_actions.pop(device, None)
        if device in ("light", "fan", "buzzer"):
            self.state[f"{device}_timer_rem_s"] = 0
        if device == "buzzer":
            self.state["buzzer_timeout_rem_s"] = 0

    def _tick_led_test_restores(self, now_mono: float) -> list[str]:
        restored: list[str] = []
        for ch_key, (end_mono, prev_mode, prev_val) in list(self._led_test_restore.items()):
            if now_mono < end_mono:
                continue
            self._led_test_restore.pop(ch_key, None)
            self._led_mode[ch_key] = prev_mode
            self._led_manual[ch_key] = prev_val
            if ch_key == "yellow":
                self.state["light_auto"] = (prev_mode == "AUTO")
                motion_val = bool(self.state.get("motion_detected", False))
                self.state["light_on"] = prev_val if prev_mode != "AUTO" else motion_val
            emer = bool(self.state.get("emergency_active") or self.state.get("mq_alert"))
            self._sync_tri_led_state(emer, None)
            restored.append(f"led_{ch_key}_restored:{prev_mode}")
        return restored

    async def _tick_single_device_timer(self, dev: str, now_mono: float) -> str | None:
        entry = self._scheduled_actions.get(dev)
        if not entry:
            self.state[f"{dev}_timer_rem_s"] = 0
            return None
        deadline, target = entry
        rem = int(math.ceil(deadline - now_mono))
        if dev == "buzzer":
            self.state["buzzer_timeout_rem_s"] = max(0, rem)
        if rem > 0:
            self.state[f"{dev}_timer_rem_s"] = rem
            return None
        self._scheduled_actions.pop(dev, None)
        self.state[f"{dev}_timer_rem_s"] = 0
        if dev == "buzzer":
            self.state["buzzer_timeout_rem_s"] = 0
            self.state["buzzer_cmd"] = "OFF"
            if self.mode == _MODE_SIM:
                self.state["buzzer_mode"] = "SIM_OFF"
        try:
            await self.set_device(dev, target, actor="timer")
            return f"{dev}={'on' if target else 'off'}"
        except (ValueError, ConnectionError) as exc:
            log.debug("Timer action skipped for %s: %s", dev, exc)
            return None

    async def tick_timers(self) -> list[str]:
        """Execute any expired non-blocking device timers and update remaining seconds."""
        now_mono = self._clock()
        fired: list[str] = []
        for dev in _DEFAULT_DEV_KEYS:
            res = await self._tick_single_device_timer(dev, now_mono)
            if res is not None:
                fired.append(res)
        fired.extend(self._tick_led_test_restores(now_mono))
        return fired

    def set_actuator_lock(self, locked: bool, actor: str) -> dict[str, Any]:
        self.serial_bridge.set_actuator_lock(locked)
        self.state["actuator_locked"] = self.serial_bridge.actuator_locked
        self.state["relay_dry_test"] = self.serial_bridge.actuator_locked
        if self.serial_bridge.actuator_locked:
            self.state["fan_on"] = False
            self.state["relay_commanded"] = False
            self.state["relay_reason"] = "ACTUATOR_SAFETY_LOCKED"
        else:
            self.state["relay_reason"] = "ACTUATOR_UNLOCKED_READY"
        self.db.log_device_action(
            actor=actor,
            device="actuator_safety_lock",
            command="lock" if locked else "unlock",
            mode=self.mode,
            success=True,
            detail="Actuator safety lock toggled after wiring verification" if not locked else "Actuator safety lock engaged",
        )
        return self.get_public_state()

    def set_buzzer_lock(self, locked: bool, actor: str) -> dict[str, Any]:
        self.serial_bridge.set_buzzer_lock(locked)
        self.state["buzzer_locked"] = self.serial_bridge.buzzer_locked
        if self.serial_bridge.buzzer_locked:
            self.state["buzzer_on"] = False
            self.state["buzzer_mode"] = "LOCKED_OFF"
        else:
            self.state["buzzer_mode"] = "OFF"
        self.db.log_device_action(
            actor=actor,
            device="buzzer_gpio25_lock",
            command="lock" if locked else "unlock",
            mode=self.mode,
            success=True,
            detail="Buzzer GPIO25 compatibility lock toggled" if not locked else "Buzzer GPIO25 electrically locked OFF",
        )
        return self.get_public_state()

    def _sync_single_esp32_led_channel(self, ch: str, esp: dict[str, Any], now_mono: float) -> None:
        if now_mono < self._led_cmd_lock_until[ch]:
            return
        mode_key = f"{ch}_led_mode"
        on_key = f"{ch}_led_on"
        if mode_key in esp:
            self._led_mode[ch] = str(esp[mode_key]).upper()
        if on_key in esp:
            self._led_manual[ch] = bool(esp[on_key])

    @staticmethod
    def _fmt_yellow_mode(light_auto: bool, light_on: bool) -> str:
        if light_auto:
            return "AUTO"
        return "ON" if light_on else "OFF"

    def _sync_esp32_led_modes(self, esp: dict[str, Any], now_mono: float) -> None:
        if now_mono >= self._led_cmd_lock_until["yellow"]:
            self.state["light_on"] = bool(esp.get("yellow_led_on", esp.get("led_on", False)))
            self.state["light_auto"] = bool(esp.get("light_auto", True))
            if "yellow_led_mode" not in esp and "light_auto" in esp:
                self._led_mode["yellow"] = self._fmt_yellow_mode(self.state["light_auto"], self.state["light_on"])
        for ch in _ALL_CHANNELS:
            self._sync_single_esp32_led_channel(ch, esp, now_mono)

    def _poll_serial_hardware(self) -> dict[str, Any]:
        snap = self.serial_bridge.snapshot()
        self.state.update(
            {
                "esp32_connected": snap["esp32_connected"],
                "esp32_port": snap["esp32_port"],
                "hardware_error": snap["esp32_error"],
                "uno_connected": snap["uno_connected"],
                "uno_port": snap["uno_port"],
                "uno_error": snap["uno_error"],
                "ignored_ports": snap["ignored_ports"],
                "actuator_locked": snap["actuator_locked"],
                "fan_auto": snap["fan_auto_mode"],
                "relay_feedback_mode": snap["relay_feedback_mode"],
                "relay_commanded": snap["relay_commanded"],
                "relay_contact_state": snap["relay_contact_state"],
                "relay_reason": snap["relay_reason"],
                "relay_dry_test": snap["actuator_locked"],
                "physical_fan_running": False,
                "fan_on": bool(snap["relay_commanded"]),
                "installed_board": snap.get("installed_board", ""),
                "esp32_phase30_ready": bool(snap.get("esp32_phase30_ready", True)),
                "d5_on": bool(snap.get("d5_on", False)),
                "d5_mode": str(snap.get("d5_mode", "OFF")),
                "d5_auto": bool(snap.get("d5_auto", True)),
                "d5_timeout_rem_s": int(snap.get("d5_timeout_rem_s", 0) or 0),
                "last_esp32_cmd_error": snap.get("last_esp32_cmd_error"),
                "uno_firmware_polarity": snap.get("uno_firmware_polarity", "UNKNOWN"),
                "serial_error_count": snap.get("serial_error_count", 0),
                "brownout_count": snap.get("brownout_count", 0),
                "last_reset_reason": snap.get("last_reset_reason"),
            }
        )

        if not snap["esp32_connected"]:
            self.state.update(
                {
                    "mq_mv": None,
                    "mq2_mv": None,
                    "mq_diag": _ESP32_DISCONN_CODE,
                    "mq2_diag": _ESP32_DISCONN_CODE,
                    "pir_ready": False,
                    "warmup_rem_s": 0,
                    "auto_off_rem_s": 0,
                }
            )
            return {
                "temperature_c": None,
                "humidity_pct": None,
                "gas_raw": None,
                "mq2_raw": None,
                "motion_detected": False,
                "sound_detected": False,
            }

        esp = snap["latest_esp32"]
        now_mono = self._clock()
        self.state["mq_mv"] = esp.get("mq_mv")
        self.state["mq_diag"] = esp.get("mq_diag", "OK_UNCALIBRATED")
        self.state["mq_alert"] = bool(esp.get("mq_alert", False))
        self.state["mq2_mv"] = esp.get("mq2_mv")
        self.state["mq2_diag"] = esp.get("mq2_diag", _MODE_NOT_CONN)
        self.state["mq2_alert"] = bool(esp.get("mq2_alert", False))
        if now_mono >= self._oled_cmd_lock_until:
            self.state["oled_on"] = bool(esp.get("oled_on", self.state.get("oled_on", True)))
            if "oled_auto" in esp:
                self.state["oled_auto"] = bool(esp["oled_auto"])
            if "oled_page" in esp:
                self.state["oled_page"] = int(esp.get("oled_page", 0))
        self.state["pir_ready"] = bool(esp.get("pir_ready", False))
        self.state["warmup_rem_s"] = int(esp.get("warmup_rem_s", 0) or 0)
        self._sync_esp32_led_modes(esp, now_mono)
        self.state["auto_off_rem_s"] = int(esp.get("auto_off_rem_s", 0) or 0)

        payload_out: dict[str, Any] = {
            "temperature_c": esp.get("temp_c"),
            "humidity_pct": esp.get("hum_pct"),
            "gas_raw": esp.get("mq_raw"),
            "motion_detected": bool(esp.get("pir", 0)),
            "sound_detected": False,
        }
        if "mq2_raw" in esp:
            payload_out["mq2_raw"] = esp.get("mq2_raw")
        return payload_out

    def _generate_simulation_sample(self, now: float) -> dict[str, Any]:
        base_temp = 27.2 + 1.8 * math.sin(now / 45.0) + random.uniform(-0.15, 0.15)
        if self.state["fan_on"]:
            base_temp -= 1.2
        base_hum = 54.0 + 3.5 * math.cos(now / 60.0) + random.uniform(-0.4, 0.4)

        if self._sim_gas_spike > 0:
            decay = 160.0 if self.state["fan_on"] else 35.0
            self._sim_gas_spike = max(0.0, self._sim_gas_spike - decay)

        gas_raw = int(max(300, min(4095, 620 + 65 * math.sin(now / 30.0) + self._sim_gas_spike + random.randint(-15, 15))))
        sound = self._sim_sound_pulse
        self._sim_sound_pulse = False

        sample: dict[str, Any] = {
            "temperature_c": round(base_temp, 2),
            "humidity_pct": round(base_hum, 2),
            "gas_raw": gas_raw,
            "motion_detected": now < self._sim_motion_until,
            "sound_detected": sound,
        }
        if self._sim_fault_sensor == "dht":
            sample["temperature_c"] = None
            sample["humidity_pct"] = None
        return sample

    async def _poll_esp32_hardware(self) -> dict[str, Any]:
        url = f"{self.settings.esp32_base_url.rstrip('/')}/api/status"
        headers = {}
        if self.settings.esp32_api_token:
            headers["X-API-Key"] = self.settings.esp32_api_token
        try:
            async with httpx.AsyncClient(timeout=self.settings.esp32_timeout_seconds) as client:
                resp = await client.get(url, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            self.state["esp32_connected"] = True
            self.state["hardware_error"] = None
            self.state["fan_on"] = bool(data.get("fan_on", self.state["fan_on"]))
            self.state["light_on"] = bool(data.get("light_on", self.state["light_on"]))
            self.state["buzzer_on"] = bool(data.get("buzzer_on", self.state["buzzer_on"]))
            self.state["auto_mode"] = bool(data.get("auto_mode", self.state["auto_mode"]))
            return data
        except Exception as exc:
            self.state["esp32_connected"] = False
            self.state["hardware_error"] = f"ESP32 connection failed: {exc}"
            return {
                "temperature_c": None,
                "humidity_pct": None,
                "gas_raw": None,
                "motion_detected": False,
                "sound_detected": False,
            }

    def _handle_legacy_buzzer_device(self, device: str, value: bool, actor: str) -> dict[str, Any]:
        self.clear_device_timer("buzzer")
        if device == "buzzer_silence":
            self.automation.set_buzzer_silenced(True)
            self.laptop_buzzer.stop(silenced=True)
            self._send_esp32_cmd_safe("D5_SILENCE")
            detail = "ESP32 D5 buzzer silenced" if self.mode == _MODE_HW else "Simulation buzzer silenced"
            self.db.log_device_action(actor, "buzzer", "silence", self.mode, True, detail)
            return self.get_public_state()

        if device == "buzzer_test":
            self.automation.set_buzzer_silenced(False)
            self.laptop_buzzer.start_beep3(source=actor)
            self._send_esp32_cmd_safe("D5_BEEP3")
            self.db.log_device_action(actor, "buzzer", "test_beep3", self.mode, True, "3 short beeps on ESP32 D5 (GPIO5)")
            return self.get_public_state()

        if value:
            self.automation.set_buzzer_silenced(False)
            self.laptop_buzzer.start_continuous(source=actor)
            if self.mode == _MODE_HW and self.state.get("esp32_connected") and self.settings.hardware_transport == _TRANSPORT_SERIAL:
                self._d5_last_burst_ts = self._clock()
            self._send_esp32_cmd_safe("D5_ON")
        else:
            self.automation.set_buzzer_silenced(True)
            self.laptop_buzzer.stop(silenced=False)
            self._send_esp32_cmd_safe("D5_OFF")
        self.db.log_device_action(actor, "buzzer", "on" if value else "off", self.mode, True, f"ESP32 D5 buzzer {'ON' if value else 'OFF'}")
        return self.get_public_state()

    def _set_serial_fan_device(self, device: str, value: bool, actor: str) -> dict[str, Any]:
        cmd_str = "on" if value else "off"
        if device == "fan_auto":
            self.serial_bridge.set_fan_auto_mode(bool(value))
            self.state["fan_auto"] = bool(value)
            detail = f"Fan automatic emergency / red-blink control {'enabled' if value else 'disabled'}"
            self.db.log_device_action(actor, device, cmd_str, self.mode, True, detail)
            return self.get_public_state()

        if self.serial_bridge.actuator_locked:
            self.db.log_device_action(actor, device, cmd_str, self.mode, False, "Blocked fan command: actuator safety lock / DRY TEST active")
            raise ValueError("Actuator safety lock active (DRY TEST / final wiring not yet confirmed). Unlock after confirming wiring.")
        self.serial_bridge.set_manual_fan(value)
        self.state.update({
            "fan_auto": False, "auto_mode": False, "fan_on": bool(value),
            "relay_commanded": bool(value), "relay_reason": "MANUAL_FAN_ON" if value else "MANUAL_FAN_OFF",
        })
        self.db.log_device_action(actor, device, cmd_str, self.mode, True, f"Commanded COM3 D7 fan={'ON' if value else 'OFF'} (no D2 feedback)")
        return self.get_public_state()

    def _set_serial_auto_or_light(self, device: str, value: bool) -> None:
        if device == "light":
            self.serial_bridge.send_esp32_command("LIGHT_ON" if value else "LIGHT_OFF")
            self.state.update({"light_auto": False, "auto_mode": False})
            self._led_mode["yellow"] = _MODE_MANUAL
            self._led_manual["yellow"] = bool(value)
            return

        if device == "auto_mode":
            self.serial_bridge.set_fan_auto_mode(bool(value))
            self.state["fan_auto"] = bool(value)
            self.state["auto_mode"] = bool(value)
            if value:
                self._led_mode = {c: "AUTO" for c in _ALL_CHANNELS}
        if value:
            self.serial_bridge.send_esp32_command("LIGHT_AUTO")
            self._send_esp32_cmd_safe("LED_AUTO")
        self.state["light_auto"] = bool(value)
        if not value:
            self._led_mode["yellow"] = _MODE_MANUAL

    def _set_device_serial_hw(self, device: str, value: bool, actor: str) -> dict[str, Any] | None:
        if device in ("fan", "fan_auto"):
            return self._set_serial_fan_device(device, value, actor)
        if not self.state["esp32_connected"]:
            if device == "light":
                self.db.log_device_action(actor, device, "on" if value else "off", self.mode, False, _ESP32_DISCONN_CODE)
            raise ConnectionError(_ERR_ESP32_DISCONN)
        self._set_serial_auto_or_light(device, value)
        return None

    async def _set_device_http_hw(self, device: str, value: bool, actor: str) -> None:
        if device == "fan" and self.state.get("actuator_locked", True):
            self.db.log_device_action(actor, device, "on" if value else "off", self.mode, False, "Blocked fan command: actuator safety lock / DRY TEST active")
            raise ValueError("Actuator safety lock active (DRY TEST / final wiring not yet confirmed). Unlock after confirming wiring.")
        if not self.state["esp32_connected"]:
            self.db.log_device_action(actor, device, "on" if value else "off", self.mode, False, _ESP32_DISCONN_CODE)
            raise ConnectionError(_ERR_ESP32_DISCONN)
        url = f"{self.settings.esp32_base_url.rstrip('/')}/api/control"
        headers = {"X-API-Key": self.settings.esp32_api_token} if self.settings.esp32_api_token else {}
        async with httpx.AsyncClient(timeout=self.settings.esp32_timeout_seconds) as client:
            resp = await client.post(url, json={"device": device, "state": bool(value)}, headers=headers)
            resp.raise_for_status()

    def _apply_auto_mode_flags(self, value: bool) -> None:
        self.state.update({"light_auto": bool(value), "fan_auto": bool(value)})
        self._led_mode["yellow"] = "AUTO" if value else _MODE_MANUAL
        if value:
            self._led_mode = {c: "AUTO" for c in _ALL_CHANNELS}

    def _apply_fan_override_flags(self, value: bool) -> None:
        self.state.update({"auto_mode": False, "fan_auto": False})
        if self.mode == _MODE_SIM:
            self.state["relay_commanded"] = bool(value)
            self.state["relay_contact_state"] = "CLOSED" if value else "OPEN"

    def _apply_light_override_flags(self, device: str, value: bool) -> None:
        if device == "light":
            self.state.update({"auto_mode": False, "light_auto": False})
            self._led_mode["yellow"] = _MODE_MANUAL
            self._led_manual["yellow"] = bool(value)
            return
        self.state["light_auto"] = bool(value)
        self._led_mode["yellow"] = "AUTO" if value else _MODE_MANUAL
        if not value:
            self._led_manual["yellow"] = bool(self.state.get("light_on", False))

    def _apply_local_device_flags(self, device: str, value: bool, field_key: str) -> None:
        if device == "fan":
            self._apply_fan_override_flags(value)
        elif device in ("light", "light_auto"):
            self._apply_light_override_flags(device, value)
        elif device == "auto_mode":
            self._apply_auto_mode_flags(value)

        self.state[field_key] = bool(value)
        if device in ("light", "light_auto", "auto_mode"):
            self._sync_tri_led_state(bool(self.state.get("emergency_active") or self.state.get("mq_alert")), None)

    async def set_device(self, device: str, value: bool, actor: str) -> dict[str, Any]:
        """Allowlisted, validated device control handler."""
        allowed = {
            "fan": "fan_on", "light": "light_on", "buzzer": "buzzer_on",
            "buzzer_silence": "buzzer_silenced", "buzzer_test": "buzzer_on",
            "auto_mode": "auto_mode", "fan_auto": "fan_auto", "light_auto": "light_auto",
        }
        if device not in allowed:
            raise ValueError(f"Unsupported device '{device}'. Allowed: {list(allowed.keys())}")

        if device in _DEFAULT_DEV_KEYS and actor != "timer":
            self.clear_device_timer(device)
        if device in ("buzzer_silence", "buzzer_test", "buzzer"):
            return self._handle_legacy_buzzer_device(device, value, actor)

        if self.mode == _MODE_HW:
            if self.settings.hardware_transport == _TRANSPORT_SERIAL:
                early = self._set_device_serial_hw(device, value, actor)
                if early is not None:
                    return early
            else:
                await self._set_device_http_hw(device, value, actor)

        self._apply_local_device_flags(device, value, allowed[device])
        self.db.log_device_action(actor, device, "on" if value else "off", self.mode, True, "Command applied")
        return self.get_public_state()

    def _sync_operating_mode(self) -> str:
        """Compute true AUTOMATIC / MANUAL / MIXED mode across all independent components."""
        flags = [
            bool(self.state.get("fan_auto", True)),
            self._led_mode["green"] == "AUTO",
            self._led_mode["yellow"] == "AUTO",
            self._led_mode["red"] == "AUTO",
            bool(self.state.get("buzzer_auto", True)),
            bool(self.state.get("oled_auto", True)),
        ]
        if all(flags):
            mode_lbl = "AUTOMATIC"
            self.state["auto_mode"] = True
        elif not any(flags):
            mode_lbl = "MANUAL"
            self.state["auto_mode"] = False
        else:
            mode_lbl = "MIXED"
            self.state["auto_mode"] = False
        self.state["operating_mode"] = mode_lbl
        return mode_lbl

    def _write_tri_led_fields(
        self,
        g_on: bool,
        y_on: bool,
        r_on: bool,
        *,
        manual_test: bool,
        color_override: str | None = None,
    ) -> None:
        self.state.update(
            {
                "green_led_on": g_on,
                "yellow_led_on": y_on,
                "light_on": y_on,
                "red_led_on": r_on,
                "green_led_mode": self._led_mode["green"],
                "yellow_led_mode": self._led_mode["yellow"],
                "red_led_mode": self._led_mode["red"],
                "led_manual_test": manual_test,
            }
        )
        if color_override is not None:
            self.state["led_color"] = color_override
        elif r_on:
            self.state["led_color"] = "RED"
        elif y_on:
            self.state["led_color"] = "YELLOW"
        elif g_on:
            self.state["led_color"] = "GREEN"
        else:
            self.state["led_color"] = "OFF"
        self._sync_operating_mode()

    def _compute_local_led_on(self, channel: str, auto_val: bool, blink_phase: bool) -> bool:
        mode = self._led_mode[channel]
        if mode == "AUTO":
            return auto_val
        if mode == _MODE_BLINK:
            return blink_phase
        if mode == "TEST":
            return True
        return bool(self._led_manual[channel])

    def _sync_tri_led_state(self, has_warning_or_spike: bool, esp_snap: dict[str, Any] | None) -> None:
        """Compute unified 3-LED states (Green GPIO18, Yellow GPIO23 == Light, Red GPIO19) with emergency override."""
        if self.mode == _MODE_HW and not self.state.get("esp32_connected"):
            self._write_tri_led_fields(False, False, False, manual_test=False, color_override="OFFLINE")
            return

        if has_warning_or_spike:
            y_on = bool(self.state.get("light_on", False)) if self._led_mode["yellow"] == "AUTO" else (self._led_mode["yellow"] == "ON")
            self._write_tri_led_fields(False, y_on, True, manual_test=False, color_override="RED")
            return

        now_mono = self._clock()
        blink_phase = (int(now_mono * 2.8) % 2) == 0
        has_esp_leds = bool(
            esp_snap
            and all(f"{c}_led_on" in esp_snap for c in _ALL_CHANNELS)
            and all(now_mono >= self._led_cmd_lock_until[c] for c in _ALL_CHANNELS)
        )
        if has_esp_leds and esp_snap is not None:
            g_on = bool(esp_snap["green_led_on"])
            y_on = bool(esp_snap["yellow_led_on"])
            r_on = bool(esp_snap["red_led_on"])
            for c in _ALL_CHANNELS:
                self._led_mode[c] = str(esp_snap.get(f"{c}_led_mode", self._led_mode[c])).upper()
        else:
            g_on = self._compute_local_led_on("green", True, blink_phase)
            y_on = self._compute_local_led_on("yellow", bool(self.state.get("light_on", False)), blink_phase)
            r_on = self._compute_local_led_on("red", False, blink_phase)

        self.state["light_auto"] = (self._led_mode["yellow"] == "AUTO")
        is_man_test = bool(r_on and self._led_mode["red"] in ("ON", _MODE_MANUAL, _MODE_BLINK, "TEST"))
        self._write_tri_led_fields(g_on, y_on, r_on, manual_test=is_man_test)

    def _dispatch_serial_led_command(self, ch: str, act: str) -> None:
        if ch == "yellow" and act in _LED_LIGHT_CMD:
            self.serial_bridge.send_esp32_command(_LED_LIGHT_CMD[act])
            return
        if ch == "all" and act == "sequence":
            self.serial_bridge.set_led_color("LED_TEST_SEQUENCE")
            return
        if ch == "all":
            cmd_all = {"on": "LED_ALL_ON", "off": "LED_ALL_OFF", "auto": "LED_ALL_AUTO"}.get(act)
            if not cmd_all:
                raise ValueError(f"Unsupported group LED action '{act}'.")
            self.serial_bridge.set_led_color(cmd_all)
            self.serial_bridge.send_esp32_command(_LED_LIGHT_CMD[act])
            return
        self.serial_bridge.set_led_color(f"LED_{ch.upper()}_{act.upper()}")

    def _apply_led_target_mode(self, targets: tuple[str, ...], act: str, now_mono: float) -> None:
        for item in targets:
            self._led_cmd_lock_until[item] = now_mono + 2.5
            if act in ("test", "sequence"):
                prev_m = self._led_mode[item] if self._led_mode[item] != "TEST" else "AUTO"
                self._led_test_restore[item] = (now_mono + 3.0, prev_m, self._led_manual[item])
                self._led_mode[item] = "TEST"
                self._led_manual[item] = True
                continue
            self._led_test_restore.pop(item, None)
            if act == "auto":
                self._led_mode[item] = "AUTO"
            elif act == "blink":
                self._led_mode[item] = _MODE_BLINK
                self._led_manual[item] = True
            else:
                self._led_mode[item] = act.upper()
                self._led_manual[item] = (act == "on")

    def _sync_yellow_after_led(self, act: str) -> None:
        self.clear_device_timer("light")
        if act == "auto":
            self.state["light_auto"] = True
            if self.mode == _MODE_SIM:
                self.state["light_on"] = bool(self.state.get("motion_detected", False))
        elif act != "sequence":
            self.state["light_auto"] = False
            self.state["light_on"] = act in ("on", "blink", "test")

    def _validate_led_command(self, ch: str, act: str) -> bool:
        if ch not in (*_ALL_CHANNELS, "all"):
            raise ValueError(f"Unsupported LED channel '{ch}'.")
        if act not in ("on", "off", "auto", "blink", "test", "sequence"):
            raise ValueError(f"Unsupported LED action '{act}'.")
        emergency_active = bool(self.state.get("emergency_active") or self.state.get("mq_alert"))
        blocked_red = ch in ("red", "all") and act != "auto"
        blocked_green = ch == "green" and act in ("on", "blink", "test")
        if emergency_active and (blocked_red or blocked_green):
            raise ValueError("Emergency override active: real emergency forces blinking Red until verified recovery.")
        return emergency_active

    def set_led_channel(self, channel: str, action: str, *, actor: str) -> dict[str, Any]:
        """Independent control of Green (GPIO18), Yellow/Light (GPIO23), Red (GPIO19), or All LEDs."""
        ch = channel.strip().lower()
        act = action.strip().lower()
        emergency_active = self._validate_led_command(ch, act)

        if self.mode == _MODE_HW:
            if not self.state.get("esp32_connected"):
                raise ConnectionError("Cannot control ESP32 LEDs: serial port is disconnected.")
            if self.settings.hardware_transport == _TRANSPORT_SERIAL:
                self._dispatch_serial_led_command(ch, act)

        targets = _ALL_CHANNELS if ch == "all" else (ch,)
        self._apply_led_target_mode(targets, act, self._clock())
        if "yellow" in targets:
            self._sync_yellow_after_led(act)

        self._state_seq += 1
        self._sync_tri_led_state(emergency_active, None)
        self.db.log_device_action(actor, f"led_{ch}", act.upper(), self.mode, True, f"LED {ch} -> {act.upper()}")
        return self.get_public_state()

    def _apply_oled_local_state(self, act: str, page: int | None) -> None:
        self._oled_cmd_lock_until = self._clock() + 2.5
        cur_page = int(self.state.get("oled_page", 0))
        if act in ("on", "off"):
            self.state["oled_on"] = (act == "on")
            return
        if act == "auto":
            self.state["oled_auto"] = True
            return
        self.state["oled_auto"] = False
        step_map = {"prev": (cur_page - 1) % 5, "next": (cur_page + 1) % 5}
        self.state["oled_page"] = int(page) if (act == "page" and page is not None) else step_map[act]

    def set_oled_control(self, action: str, page: int | None = None, *, actor: str = "user") -> dict[str, Any]:
        """Independent OLED Display control (ON, OFF, PREV, NEXT, AUTO, PAGE_0..4)."""
        act = action.strip().lower()
        if act not in ("on", "off", "prev", "next", "auto", "page"):
            raise ValueError(f"Unsupported OLED action '{action}'.")
        if act == "page" and (page is None or not (0 <= int(page) <= 4)):
            raise ValueError("OLED page index must be between 0 and 4 (Pages 1..5).")
        cmd = f"OLED_PAGE_{int(page)}" if act == "page" and page is not None else f"OLED_{act.upper()}"

        if self.mode == _MODE_HW:
            if not self.state.get("esp32_connected"):
                raise ConnectionError("Cannot control OLED display: ESP32 is disconnected.")
            if self.settings.hardware_transport == _TRANSPORT_SERIAL:
                self.serial_bridge.set_oled(cmd)

        self._apply_oled_local_state(act, page)
        self._state_seq += 1
        self._sync_operating_mode()
        self.db.log_device_action(actor, "oled", cmd, self.mode, True, f"OLED {cmd}")
        return self.get_public_state()

    def set_buzzer_control(self, action: str, *, actor: str = "user") -> dict[str, Any]:
        """Independent Buzzer control (ON, OFF, BEEP1, BEEP3, BEEP4, SILENCE, AUTO) on GPIO5/Laptop."""
        act = action.strip().lower()
        if act not in ("on", "off", "beep1", "beep3", "beep4", "silence", "auto"):
            raise ValueError(f"Unsupported buzzer action '{action}'.")
        if self.mode == _MODE_HW and act in ("on", "beep1", "beep3", "beep4", "auto") and not self.state.get("esp32_connected"):
            raise ConnectionError("Cannot activate ESP32 D5 buzzer: ESP32 is disconnected.")

        self.clear_device_timer("buzzer")
        self.state["buzzer_auto"] = (act == "auto")
        if act in ("silence", "off"):
            self.automation.set_buzzer_silenced(True)
            self.laptop_buzzer.stop(silenced=(act == "silence"))
        elif act == "auto":
            self.automation.set_buzzer_silenced(False)
            self.laptop_buzzer.stop(silenced=False)
        else:
            self.automation.set_buzzer_silenced(False)
            laptop_starter = {
                "on": self.laptop_buzzer.start_continuous,
                "beep1": self.laptop_buzzer.start_beep1,
                "beep3": self.laptop_buzzer.start_beep3,
                "beep4": self.laptop_buzzer.start_beep4,
            }[act]
            laptop_starter(source=actor)

        self._send_esp32_cmd_safe(f"D5_{act.upper()}")
        self._state_seq += 1
        self._sync_operating_mode()
        self.db.log_device_action(actor, "buzzer_d5", act.upper(), self.mode, True, f"Buzzer {act.upper()}")
        return self.get_public_state()

    def restore_all_automation(self, *, actor: str = "user") -> dict[str, Any]:
        """Restore all independent components cleanly back to AUTOMATIC mode (preserving safety locks)."""
        self.serial_bridge.set_fan_auto_mode(True)
        self.state.update({"fan_auto": True, "buzzer_auto": True, "oled_auto": True, "light_auto": True})
        self._led_mode = {c: "AUTO" for c in _ALL_CHANNELS}
        self._led_test_restore.clear()
        self.automation.set_buzzer_silenced(False)
        for cmd in ("LIGHT_AUTO", "OLED_AUTO", "LED_ALL_AUTO", "D5_AUTO"):
            self._send_esp32_cmd_safe(cmd)
        self._state_seq += 1
        self._sync_tri_led_state(bool(self.state.get("emergency_active") or self.state.get("mq_alert")), None)
        self.db.log_device_action(actor, "system", "restore_all_auto", self.mode, True, "All components restored to AUTO")
        return self.get_public_state()

    def run_scheduled_report_tick(
        self,
        *,
        now_utc: datetime | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Single aligned 5-minute IST Telegram reporter with anti-duplicate lock & offline queue."""
        with self._report_lock:
            now_dt = now_utc or datetime.now(timezone.utc)
            if now_dt.tzinfo is None:
                now_dt = now_dt.replace(tzinfo=timezone.utc)
            now_ist = get_ist_now(now_dt, self.settings.report_timezone)
            bucket = current_5min_bucket(now_ist)
            nst = self.db.get_notification_state()
            last_bucket = str(nst.get("last_report_bucket") or "")

            # Flush previously queued notifications whenever Telegram works
            flush_info = {"flushed": 0, "remaining": 0}
            if self.notifier.is_enabled():
                flush_info = self.notifier.flush_queue_sync()

            if not force and self.notifier.routine_paused:
                return {"sent": False, "reason": "routine_reports_paused", "bucket": bucket, "flush": flush_info}

            if not force and bucket == last_bucket:
                return {"sent": False, "reason": "already_sent_in_bucket", "bucket": bucket, "flush": flush_info}

            missed = int(self.db.get_notification_state().get("missed_report_count") or 0)
            rep = generate_5min_report(
                self.db,
                self.get_public_state(),
                now_utc=now_dt,
                tz_name=self.settings.report_timezone,
                missed_reports=missed,
            )
            if not self.notifier.is_enabled():
                return {"sent": False, "reason": "telegram_disabled_or_unconfigured", "bucket": bucket, "report": rep}

            res = self.notifier.send_message_sync(
                rep["text"],
                category="report",
                severity="info",
                queue_on_failure=True,
            )
            if res.get("ok"):
                self.db.update_notification_state(
                    last_report_bucket=bucket,
                    last_report_ts=res.get("sent_at") or utc_now_iso(),
                    missed_report_count=0,
                )
            else:
                self.db.update_notification_state(
                    last_report_bucket=bucket,
                    missed_report_count=missed + 1,
                )
            return {"sent": bool(res.get("ok")), "queued": bool(res.get("queued")), "bucket": bucket, "report": rep}

    def acknowledge_emergency(self, actor: str) -> dict[str, Any]:
        snap = self.emergency.acknowledge()
        self.automation.set_buzzer_silenced(True)
        self.laptop_buzzer.stop(silenced=True)
        self.state.update(snap)
        self.db.log_device_action(actor, "emergency", "acknowledge", self.mode, True, "Emergency acknowledged & alarm silenced")
        return self.get_public_state()

    def _build_hw_buzzer_snapshot(self, buz_snap: dict[str, Any]) -> dict[str, Any]:
        if self.mode != _MODE_HW:
            return buz_snap
        buz_snap["buzzer_output_device"] = "ESP32 D5 (GPIO5)"
        if self.state.get("d5_mode") and self.state.get("esp32_phase30_ready") and self.state.get("d5_on"):
            buz_snap["buzzer_on"] = True
            buz_snap["buzzer_mode"] = str(self.state.get("d5_mode", "ON"))
        if not self.state.get("esp32_connected"):
            buz_snap["buzzer_reason"] = "ESP32 COM4 disconnected (D5 buzzer offline)"
        elif buz_snap["buzzer_on"]:
            buz_snap["buzzer_reason"] = "ESP32 D5 buzzer active (GPIO5)"
        elif buz_snap["buzzer_mode"] in ("BEEP1", "BEEP3", "BEEP4"):
            buz_snap["buzzer_reason"] = f"Playing short beeps on ESP32 D5 ({buz_snap['buzzer_mode']})"
        elif buz_snap["buzzer_silenced"]:
            buz_snap["buzzer_reason"] = "ESP32 D5 buzzer silenced"
        else:
            buz_snap["buzzer_reason"] = "ESP32 D5 buzzer ready (GPIO5)"
        return buz_snap

    def _resolve_raw_fan_command(self) -> str:
        if self.mode == _MODE_HW and not self.state.get("uno_connected"):
            return "OFFLINE"
        if self.mode == _MODE_HW and self.state.get("actuator_locked", True):
            return "LOCKED_OFF"
        return "FAN_ON" if self.state.get("relay_commanded") else "FAN_OFF"

    def get_public_state(self) -> dict[str, Any]:
        sess = getattr(self, "session_manager", None)
        now_mono = self._clock()
        self._state_seq += 1
        op_mode = self._sync_operating_mode()
        timers = {
            f"{dev}_timer_rem_s": max(0, int(math.ceil(self._scheduled_actions[dev][0] - now_mono)))
            if dev in self._scheduled_actions
            else 0
            for dev in _DEFAULT_DEV_KEYS
        }
        buz_snap = self._build_hw_buzzer_snapshot(self.laptop_buzzer.snapshot())
        tg_snap = self.notifier.status_snapshot()
        tg_snap["next_report_ist"] = next_5min_slot_iso(get_ist_now(None, self.settings.report_timezone))
        return {
            **self.state,
            **timers,
            **buz_snap,
            "state_seq": self._state_seq,
            "operating_mode": op_mode,
            "fan_controller_command": self._resolve_raw_fan_command(),
            "telegram": tg_snap,
            "locations": self.db.list_locations(),
            "rules": self.db.get_rules(),
            "unacked_alerts": len(self.db.get_alerts(limit=50, only_unacked=True)),
            "session": sess.snapshot() if sess is not None else {"status": "standby", "active": False, "remaining_s": 0, "duration_s": 600},
        }
