"""Intelligent automation rule engine with hysteresis, timeout, and sensor-fault safety."""

from datetime import datetime
from typing import Any


class AutomationEngine:
    """Evaluates room sensor telemetry against user-configured rules."""

    def __init__(
        self,
        min_fan_run_seconds: float = 0.0,
        emergency_only: bool = False,
        critical_temp_c: float = 38.0,
    ) -> None:
        self._last_motion_ts: float | None = None
        self._last_clap_ts: float = 0.0
        self._gas_vent_active: bool = False
        self._temp_fan_active: bool = False
        self._buzzer_silenced: bool = False
        self._min_fan_run_seconds: float = max(0.0, float(min_fan_run_seconds))
        self._emergency_only: bool = bool(emergency_only)
        self._critical_temp_c: float = float(critical_temp_c)
        self._fan_on_since: float | None = None

    def set_buzzer_silenced(self, silenced: bool) -> None:
        self._buzzer_silenced = bool(silenced)

    def _is_emergency_fan_signal(self, state: dict[str, Any], mq2_elevated: bool, temp_c: Any) -> bool:
        red_mode = str(state.get("red_led_mode") or "AUTO").upper()
        led_color = str(state.get("led_color") or "").upper()
        red_blinking = (led_color == "RED" and red_mode == "AUTO") or red_mode == "BLINK"
        crit_temp = temp_c is not None and float(temp_c) >= self._critical_temp_c
        return bool(
            self._gas_vent_active
            or mq2_elevated
            or state.get("emergency_active")
            or red_blinking
            or crit_temp
        )

    def _compute_desired_fan(self, state: dict[str, Any], rules: dict[str, Any], mq2_elevated: bool, now_ts: float) -> bool:
        temp_c = state.get("temperature_c")
        if self._emergency_only:
            raw_fan = self._is_emergency_fan_signal(state, mq2_elevated, temp_c)
        else:
            temp_thresh = float(rules.get("temp_threshold_c", 30.0))
            temp_hyst = float(rules.get("temp_hysteresis_c", 1.5))
            if rules.get("temp_fan_enabled", True) and temp_c is not None:
                if temp_c >= temp_thresh:
                    self._temp_fan_active = True
                elif temp_c <= (temp_thresh - temp_hyst):
                    self._temp_fan_active = False
            else:
                self._temp_fan_active = False
            raw_fan = bool(self._gas_vent_active or self._temp_fan_active)
            if mq2_elevated:
                self._fan_on_since = None
                return False

        if raw_fan:
            if self._fan_on_since is None:
                self._fan_on_since = now_ts
            return True
        if (
            self._fan_on_since is not None
            and self._min_fan_run_seconds > 0.0
            and (now_ts - self._fan_on_since) < self._min_fan_run_seconds
        ):
            return True
        self._fan_on_since = None
        return False

    @staticmethod
    def _within_schedule(rules: dict[str, Any], now_dt: datetime) -> bool:
        if not rules.get("schedule_enabled", False):
            return True
        start_str = str(rules.get("schedule_start", "07:00"))
        end_str = str(rules.get("schedule_end", "23:00"))
        try:
            sh, sm = map(int, start_str.split(":"))
            eh, em = map(int, end_str.split(":"))
            now_mins = now_dt.hour * 60 + now_dt.minute
            start_mins = sh * 60 + sm
            end_mins = eh * 60 + em
            if start_mins <= end_mins:
                return start_mins <= now_mins <= end_mins
            return now_mins >= start_mins or now_mins <= end_mins
        except ValueError:
            return True

    def evaluate(
        self,
        state: dict[str, Any],
        rules: dict[str, Any],
        now_ts: float,
        now_dt: datetime | None = None,
    ) -> dict[str, Any]:
        """
        Compute recommended device actions and alerts.
        Returns dict with keys:
          - fan_on: bool | None (None means leave as-is / manual)
          - light_on: bool | None
          - buzzer_on: bool
          - alerts: list[(severity, code, message)]
        """
        now_dt = now_dt or datetime.now()
        alerts: list[tuple[str, str, str]] = []
        health = state.get("sensor_health", {})

        # 1. Sensor malfunction safety checks (always active)
        for sensor_name, info in health.items():
            if not info.get("ok", False):
                alerts.append(
                    (
                        "warning",
                        f"SENSOR_FAULT_{sensor_name.upper()}",
                        f"Sensor '{sensor_name}' reported invalid data: {info.get('reason', 'unknown')}",
                    )
                )

        # If manual mode is active, do not override actuators automatically
        if not state.get("auto_mode", True):
            return {
                "fan_on": None,
                "light_on": None,
                "buzzer_on": False,
                "alerts": alerts,
            }

        if not self._within_schedule(rules, now_dt):
            return {
                "fan_on": None,
                "light_on": None,
                "buzzer_on": False,
                "alerts": alerts,
            }

        # 2. Gas ventilation (MQ-135) & combustible smoke/gas (MQ-2) with hysteresis
        gas_pct = state.get("gas_relative_pct")
        gas_thresh = float(rules.get("gas_threshold_pct", 45.0))
        gas_hyst = float(rules.get("gas_hysteresis_pct", 8.0))
        mq2_pct = state.get("mq2_relative_pct")
        mq2_elevated = mq2_pct is not None and float(mq2_pct) >= gas_thresh
        if mq2_elevated:
            alerts.append(
                (
                    "critical",
                    "MQ2_COMBUSTIBLE_GAS",
                    f"Elevated relative MQ-2 combustible gas/smoke reading ({float(mq2_pct):.1f}% >= {gas_thresh:.1f}%). Emergency alert & buzzer only (relay kept safe).",
                )
            )
        if rules.get("gas_ventilation_enabled", True) and (gas_pct is not None or state.get("mq_alert")):
            if bool(state.get("mq_alert")) and (gas_pct is None or gas_pct < gas_thresh):
                self._gas_vent_active = True
                alerts.append(
                    (
                        "warning",
                        "AIR_SPIKE_DETECTED",
                        "Small MQ-135 air-quality spike detected above baseline. Fan ventilation & 4-beep alert activated.",
                    )
                )
            elif gas_pct is not None and gas_pct >= gas_thresh:
                self._gas_vent_active = True
                alerts.append(
                    (
                        "critical",
                        "GAS_ELEVATED",
                        f"Elevated relative MQ gas reading ({gas_pct:.1f}% >= {gas_thresh:.1f}%). Ventilation activated.",
                    )
                )
            elif gas_pct is None or gas_pct <= max(0.0, gas_thresh - gas_hyst):
                self._gas_vent_active = False
                self._buzzer_silenced = False
        else:
            self._gas_vent_active = False
            if not mq2_elevated:
                self._buzzer_silenced = False

        desired_fan = self._compute_desired_fan(state, rules, mq2_elevated, now_ts)
        desired_buzzer = bool(
            (self._gas_vent_active or mq2_elevated) and rules.get("buzzer_alert_enabled", True) and not self._buzzer_silenced
        )

        # 4. Motion-based lighting + timeout + clap toggle
        desired_light: bool | None = state.get("light_on", False)
        motion = bool(state.get("motion_detected", False))
        sound = bool(state.get("sound_detected", False))
        timeout_sec = max(5, int(rules.get("light_timeout_seconds", 45)))

        if sound and rules.get("clap_light_enabled", True):
            if (now_ts - self._last_clap_ts) >= 0.8:
                self._last_clap_ts = now_ts
                desired_light = not bool(desired_light)
                if desired_light:
                    self._last_motion_ts = now_ts

        if rules.get("motion_light_enabled", True):
            if motion:
                self._last_motion_ts = now_ts
                desired_light = True
            elif (
                desired_light
                and self._last_motion_ts is not None
                and (now_ts - self._last_motion_ts) >= timeout_sec
            ):
                desired_light = False

        return {
            "fan_on": desired_fan,
            "light_on": desired_light,
            "buzzer_on": desired_buzzer,
            "alerts": alerts,
        }

    @staticmethod
    def evaluate_led_mode(
        state: dict[str, Any],
        rules: dict[str, Any],
        critical_temp_c: float = 38.0,
        mq2_alert_pct: float = 45.0,
    ) -> str:
        """
        Tri-color Room LED mode (GPIO18 Green / GPIO23 Yellow / GPIO19 Red):
          - RED: Emergency (critical temp, elevated MQ-2 combustible/smoke, or elevated MQ-135)
          - YELLOW: PIR motion active / 30s auto-off window OR sensor fault / ESP32 offline
          - GREEN: Normal verified operation
        """
        temp_c = state.get("temperature_c")
        mq135_pct = state.get("gas_relative_pct")
        mq2_pct = state.get("mq2_relative_pct")
        gas_thresh = float(rules.get("gas_threshold_pct", 45.0))

        if (
            state.get("emergency_active")
            or bool(state.get("mq_alert"))
            or (temp_c is not None and float(temp_c) >= critical_temp_c)
            or (mq2_pct is not None and float(mq2_pct) >= mq2_alert_pct)
            or (mq135_pct is not None and float(mq135_pct) >= gas_thresh)
        ):
            return "RED"

        is_sim = bool(state.get("is_simulated"))
        esp_ok = bool(state.get("esp32_connected"))
        if not is_sim and not esp_ok:
            return "OFFLINE"

        health = state.get("sensor_health", {}) or {}
        has_fault = any(not info.get("ok", True) for info in health.values())
        motion_or_timer = bool(state.get("motion_detected")) or int(state.get("auto_off_rem_s") or 0) > 0
        if has_fault or motion_or_timer:
            return "YELLOW"
        return "GREEN"
