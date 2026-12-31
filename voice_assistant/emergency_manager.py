"""Emergency Trigger, RLock Safety, Anti-Spam Guard, Recovery Notice & Honest Hardware Status."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from backend.config import Settings
from backend.database.db import Database, utc_now_iso
from voice_assistant.notification_service import TelegramNotificationService
from voice_assistant.report_generator import get_ist_now


class EmergencyManager:
    """
    Evaluates high-severity SmartRoom emergencies:
      - Critical temperature >= settings.critical_temp_c (default 38.0°C)
      - High uncalibrated MQ-2 smoke/combustible gas >= settings.mq2_alert_pct
      - High uncalibrated MQ-135 air anomaly >= rules.gas_threshold_pct

    Invariants (Phase 23):
      - Uses RLock + unlocked snapshot helper so acknowledge() never deadlocks.
      - Acknowledgement suppresses local buzzer/repeat spam only; it NEVER clears
        active hazard state or implies recovery.
      - Missing telemetry (None / ESP32 offline) NEVER causes a false recovery notice.
      - Numeric changes within the same hazard categories do NOT reset acknowledgement.
      - Newly appearing hazard categories DO trigger an immediate alert.
      - Persists/restores emergency_active & reason across restarts in SQLite.
    """

    def __init__(
        self,
        settings: Settings,
        db: Database,
        notifier: TelegramNotificationService,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.notifier = notifier
        self._clock = clock or time.monotonic
        self._lock = threading.RLock()
        self.active: bool = False
        self.reason: str = ""
        self._active_categories: set[str] = set()
        self.acknowledged: bool = False
        self._last_sent_mono: float | None = None
        self._started_mono: float | None = None
        self._restore_persisted_state()

    def _restore_persisted_state(self) -> None:
        try:
            nst = self.db.get_notification_state()
            if int(nst.get("emergency_active") or 0) == 1:
                self.active = True
                self.reason = str(nst.get("last_emergency_reason") or "PERSISTED_EMERGENCY")
                self.acknowledged = bool(int(nst.get("emergency_acknowledged") or 0))
                for cat in ("HIGH_TEMP", "MQ2_COMBUSTIBLE_GAS", "MQ135_ELEVATED"):
                    if cat in self.reason:
                        self._active_categories.add(cat)
        except Exception:
            pass

    @staticmethod
    def _extract_hazards(
        state: dict[str, Any],
        rules: dict[str, Any],
        crit_temp: float,
        mq2_thresh: float,
    ) -> tuple[list[str], set[str], set[str]]:
        """Return (reasons, active_categories, readable_categories)."""
        temp = state.get("temperature_c")
        mq2_pct = state.get("mq2_relative_pct")
        mq135_pct = state.get("gas_relative_pct")
        gas_thresh = float(rules.get("gas_threshold_pct", 45.0))

        reasons: list[str] = []
        cats: set[str] = set()
        readable_cats: set[str] = set()

        if temp is not None:
            readable_cats.add("HIGH_TEMP")
            if float(temp) >= crit_temp:
                cats.add("HIGH_TEMP")
                reasons.append(f"HIGH_TEMP ({float(temp):.1f}°C >= {crit_temp:.1f}°C)")

        if mq2_pct is not None:
            readable_cats.add("MQ2_COMBUSTIBLE_GAS")
            if float(mq2_pct) >= mq2_thresh:
                cats.add("MQ2_COMBUSTIBLE_GAS")
                reasons.append(f"MQ2_COMBUSTIBLE_GAS ({float(mq2_pct):.1f}% >= {mq2_thresh:.1f}% Uncal)")

        if mq135_pct is not None:
            readable_cats.add("MQ135_ELEVATED")
            if float(mq135_pct) >= gas_thresh:
                cats.add("MQ135_ELEVATED")
                reasons.append(f"MQ135_ELEVATED ({float(mq135_pct):.1f}% >= {gas_thresh:.1f}% Uncal)")

        return reasons, cats, readable_cats

    def evaluate_state(self, state: dict[str, Any], rules: dict[str, Any]) -> dict[str, Any]:
        """Evaluate current telemetry and return emergency state + send alert/recovery if due."""
        crit_temp = float(self.settings.critical_temp_c)
        mq2_thresh = float(self.settings.mq2_alert_pct)
        reasons, cats, readable_cats = self._extract_hazards(state, rules, crit_temp, mq2_thresh)

        now_mono = self._clock()
        reason_str = " + ".join(reasons)
        message_to_send: str | None = None
        kind: str | None = None

        with self._lock:
            if cats:
                was_active = self.active
                new_cats = cats - self._active_categories
                self.active = True
                self.reason = reason_str
                self._active_categories = set(cats)
                if not was_active:
                    self._started_mono = now_mono
                    self.acknowledged = False
                elif new_cats:
                    # A distinct new hazard class occurred while another was active
                    self.acknowledged = False

                repeat_s = max(15.0, float(self.settings.emergency_repeat_seconds))
                due_initial = (self._last_sent_mono is None) or bool(new_cats)
                due_repeat = (
                    self._last_sent_mono is not None
                    and not self.acknowledged
                    and (now_mono - self._last_sent_mono) >= repeat_s
                )
                if (due_initial or due_repeat) and self.settings.emergency_alerts_enabled:
                    is_repeat = bool(self._last_sent_mono is not None and not new_cats)
                    self._last_sent_mono = now_mono
                    kind = "emergency_repeat" if is_repeat else "emergency"
                    message_to_send = self._format_emergency_text(state, reason_str, cats, is_repeat=is_repeat)
                    self.db.update_notification_state(
                        emergency_active=1,
                        emergency_acknowledged=int(bool(self.acknowledged)),
                        last_emergency_sent_ts=utc_now_iso(),
                        last_emergency_reason=reason_str,
                    )
            else:
                if self.active:
                    # Do NOT falsely recover if sensors responsible for active emergency went offline (None)
                    missing_active_sensors = self._active_categories - readable_cats
                    if missing_active_sensors and not readable_cats:
                        # All sensors missing -> hold emergency active, never emit fake recovery
                        return self._snapshot_unlocked()

                    # Recover ONLY if every active hazard sensor is readable and normal
                    if not missing_active_sensors:
                        prev_reason = self.reason
                        self.active = False
                        self.reason = ""
                        self._active_categories = set()
                        self.acknowledged = False
                        self._last_sent_mono = None
                        self._started_mono = None
                        self.db.update_notification_state(
                            emergency_active=0,
                            emergency_acknowledged=0,
                            last_emergency_reason="",
                        )
                        if self.settings.emergency_alerts_enabled:
                            kind = "emergency_recovery"
                            message_to_send = self._format_recovery_text(state, prev_reason)

            snap = self._snapshot_unlocked()

        if message_to_send and kind:
            self.notifier.send_message_sync(
                message_to_send,
                category=kind,
                severity="critical" if kind != "emergency_recovery" else "info",
                queue_on_failure=True,
            )

        return snap

    def acknowledge(self) -> dict[str, Any]:
        """Acknowledge alarm safely without deadlock or clearing the hazard."""
        with self._lock:
            self.acknowledged = True
            self.db.update_notification_state(emergency_acknowledged=1)
            return self._snapshot_unlocked()

    def _describe_actuator_status(self, state: dict[str, Any]) -> str:
        esp_ok = bool(state.get("esp32_connected"))
        uno_ok = bool(state.get("uno_connected"))
        is_sim = bool(state.get("is_simulated"))
        locked = bool(state.get("actuator_locked", True))
        lap_buz = bool(state.get("buzzer_on"))

        if is_sim:
            buz_txt = "SIMULATED Buzzer Active" if lap_buz else "SIMULATED Buzzer OFF"
            led_txt = "SIMULATED Red LED"
            rel_txt = "SIMULATED Relay"
        else:
            buz_txt = (
                "Laptop Speaker active; Physical ESP32 D5 buzzer "
                + ("pulse requested" if (esp_ok and lap_buz) else "UNVERIFIED (ESP32 offline)" if not esp_ok else "idle")
            )
            led_txt = (
                f"Red LED command={state.get('led_color') or 'RED'} (physical LED feedback unverified)"
                if esp_ok
                else "Physical LEDs: HARDWARE UNAVAILABLE (ESP32 offline)"
            )
            rel_txt = (
                "Fan Relay: HARDWARE LOCKED OFF"
                if locked
                else ("Fan Relay: HARDWARE UNAVAILABLE (UNO offline)" if not uno_ok else "Fan Relay: COMMANDED OFF (No D2 feedback)")
            )
        return f"{buz_txt} | {led_txt} | {rel_txt}"

    def _format_emergency_text(
        self,
        state: dict[str, Any],
        reason: str,
        cats: set[str],
        *,
        is_repeat: bool = False,
    ) -> str:
        ist = get_ist_now(datetime.now(timezone.utc), self.settings.report_timezone)
        temp = state.get("temperature_c")
        mq135 = state.get("gas_raw")
        mq2 = state.get("mq2_raw")
        sim_tag = " [SIMULATED]" if state.get("is_simulated") else ""
        header = (
            f"🚨⚠️ REMINDER: JARVIS AI EMERGENCY{sim_tag} 🚨⚠️"
            if is_repeat
            else f"🚨🚨🚨 JARVIS AI EMERGENCY{sim_tag} 🚨🚨🚨"
        )
        icon = "💨 " if "MQ2_COMBUSTIBLE_GAS" in cats else ("🔥 " if "HIGH_TEMP" in cats else "🌫 ")
        reading = (
            f"Temp={f'{temp:.1f}°C' if temp is not None else 'UNAVAILABLE'}, "
            f"MQ-135={f'{mq135}/4095 (Uncal)' if mq135 is not None else 'UNAVAILABLE'}, "
            f"MQ-2={f'{mq2}/4095 (Uncal)' if mq2 is not None else 'UNAVAILABLE'}"
        )
        thresh = f"Temp>={self.settings.critical_temp_c:.1f}°C | MQ-2/Gas>={self.settings.mq2_alert_pct:.1f}% (Uncal)"

        if "MQ2_COMBUSTIBLE_GAS" in cats or "MQ135_ELEVATED" in cats:
            guidance = (
                "EVACUATE affected room immediately. Do NOT toggle electrical switches, relays, or fans "
                "inside the room (spark hazard) and avoid open flames. Ventilate from outside only if safe; "
                "ordinary relay auto-switching is suppressed by software safety interlock."
            )
        else:
            guidance = (
                "Verify room temperature safely from outside or doorway, check ventilation hardware status, "
                "and clear heat sources immediately."
            )

        return (
            f"{header}\n"
            f"Location: {self.settings.location_label}\n"
            f"Date: {ist.strftime('%d-%b-%Y')}\n"
            f"Time: {ist.strftime('%I:%M:%S %p IST')}\n"
            f"Alert type: {icon}{reason}\n"
            f"Severity: CRITICAL\n"
            f"Sensor reading: {reading}\n"
            f"Threshold: {thresh}\n"
            f"Alarm status: {self._describe_actuator_status(state)}\n"
            f"Recommended action: {guidance}"
        )

    def _format_recovery_text(self, state: dict[str, Any], prev_reason: str) -> str:
        ist = get_ist_now(datetime.now(timezone.utc), self.settings.report_timezone)
        temp = state.get("temperature_c")
        return (
            f"✅ JARVIS AI — CONDITION RECOVERED\n"
            f"Location: {self.settings.location_label}\n"
            f"Date: {ist.strftime('%d-%b-%Y')} | Time: {ist.strftime('%I:%M %p IST')}\n"
            f"Cleared Alert: {prev_reason or 'Normal'}\n"
            f"Current Temp: {f'{temp:.1f}°C' if temp is not None else 'UNAVAILABLE'}\n"
            f"Verified sensor telemetry returned within configured safety thresholds."
        )

    def _snapshot_unlocked(self) -> dict[str, Any]:
        return {
            "emergency_active": self.active,
            "emergency_reason": self.reason,
            "emergency_acknowledged": self.acknowledged,
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._snapshot_unlocked()
