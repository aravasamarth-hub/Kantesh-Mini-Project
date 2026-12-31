"""5-Minute Aligned IST Environmental Report Generator for JARVIS AI (Honest Status & Transition-Based)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from backend.database.db import Database


def get_ist_now(now_utc: datetime | None = None, tz_name: str = "Asia/Kolkata") -> datetime:
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    try:
        return base.astimezone(ZoneInfo(tz_name))
    except Exception:
        return base.astimezone(timezone(timedelta(hours=5, minutes=30)))


def current_5min_bucket(now_local: datetime) -> str:
    """Return canonical aligned 5-minute IST bucket key (e.g., 2026-12-30T03:15)."""
    aligned_min = (now_local.minute // 5) * 5
    slot = now_local.replace(minute=aligned_min, second=0, microsecond=0)
    return slot.strftime("%Y-%m-%dT%H:%M")


def next_5min_slot_iso(now_local: datetime) -> str:
    aligned_min = (now_local.minute // 5) * 5
    slot = now_local.replace(minute=aligned_min, second=0, microsecond=0) + timedelta(minutes=5)
    return slot.strftime("%I:%M %p IST")


def _fmt_value(val: Any, suffix: str = "", offline_label: str = "UNAVAILABLE") -> str:
    if val is None:
        return offline_label
    if isinstance(val, float):
        return f"{val:.1f}{suffix}"
    return f"{val}{suffix}"


def _fmt_zero_safe(val: Any, suffix: str = "", default_txt: str = "N/A") -> str:
    if val is None:
        return default_txt
    if isinstance(val, float):
        return f"{val:.1f}{suffix}"
    return f"{val}{suffix}"


def _format_last_seen_ist(ts_iso: str | None, tz_name: str = "Asia/Kolkata") -> str:
    if not ts_iso:
        return "None recorded"
    try:
        dt = datetime.fromisoformat(ts_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return get_ist_now(dt, tz_name).strftime("%d-%b %I:%M %p IST")
    except Exception:
        return str(ts_iso)


def _select_report_banner(state: dict[str, Any], unacked: int) -> tuple[str, str]:
    """
    Dynamically select header symbol and honest overall status label:
      🔴 Emergency
      ⚪ Hardware offline
      🔵 Simulation
      🟠 Warning
      🟡 Warm-up or calibration pending
      🟢 Healthy monitoring
    """
    is_sim = bool(state.get("is_simulated"))
    esp_ok = bool(state.get("esp32_connected"))
    emerg = bool(state.get("emergency_active"))
    health = state.get("sensor_health", {}) or {}
    has_fault = any(not info.get("ok", True) for info in health.values())
    pir_ready = bool(state.get("pir_ready", True))
    mq_diag = str(state.get("mq_diag") or "").upper()

    if emerg:
        return "🔴", f"EMERGENCY ({state.get('emergency_reason') or 'CRITICAL'})"
    if not is_sim and not esp_ok:
        return "⚪", "HARDWARE OFFLINE (Local JARVIS Active)"
    if is_sim:
        return "🔵", "SIMULATION MODE (Uncalibrated Sandbox)"
    if unacked > 0 or has_fault:
        return "🟠", f"WARNING ({unacked} active alerts)"
    if not pir_ready or "WARM" in mq_diag or "UNCAL" in mq_diag:
        return "🟡", "WARM-UP / UNCALIBRATED MONITORING"
    return "🟢", "HEALTHY MONITORING"


def generate_5min_report(
    db: Database,
    state: dict[str, Any],
    *,
    now_utc: datetime | None = None,
    tz_name: str = "Asia/Kolkata",
    missed_reports: int = 0,
) -> dict[str, Any]:
    """Build exact 5-minute JARVIS SmartRoom Telegram status report with honest hardware states."""
    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    now_ist = get_ist_now(now_dt, tz_name)
    since_iso = (now_dt - timedelta(minutes=5)).isoformat()
    mode = str(state.get("mode", "hardware"))
    stats = db.get_stats_since(since_iso, mode=mode)

    esp_ok = bool(state.get("esp32_connected"))
    uno_ok = bool(state.get("uno_connected"))
    is_sim = bool(state.get("is_simulated"))
    unacked = int(state.get("unacked_alerts") or 0)
    header_icon, overall = _select_report_banner(state, unacked)

    temp = state.get("temperature_c")
    hum = state.get("humidity_pct")
    mq135 = state.get("gas_raw")
    mq135_pct = state.get("gas_relative_pct")
    mq2 = state.get("mq2_raw")
    mq2_pct = state.get("mq2_relative_pct")

    if not esp_ok and not is_sim:
        last_valid = stats.get("last_valid")
        last_ts = _format_last_seen_ist(last_valid.get("timestamp") if last_valid else None, tz_name)
        temp_line = f"UNAVAILABLE (ESP32 OFFLINE; last seen {last_ts})"
        hum_line = "UNAVAILABLE"
        mq135_line = "UNAVAILABLE"
        mq2_line = "UNAVAILABLE"
        pir_line = f"UNAVAILABLE (Last motion: {_format_last_seen_ist(stats.get('last_motion_ts'), tz_name)})"
        led_green_line = "UNVERIFIED (ESP32 OFFLINE)"
        led_yellow_line = "UNVERIFIED (ESP32 OFFLINE)"
        led_red_line = "UNVERIFIED (ESP32 OFFLINE)"
        buz_line = f"Physical buzzer: UNVERIFIED (ESP32 OFFLINE) | Laptop Speaker: {state.get('buzzer_mode') or 'OFF'}"
    else:
        sim_suffix = " [SIMULATED]" if is_sim else ""
        t_avg = f" (5m Avg: {stats['avg_temp']:.1f}°C)" if stats.get("avg_temp") is not None else ""
        temp_line = f"{_fmt_value(temp, '°C')}{t_avg}{sim_suffix}"
        h_avg = f" (5m Avg: {stats['avg_hum']:.1f}%)" if stats.get("avg_hum") is not None else ""
        hum_line = f"{_fmt_value(hum, '%')}{h_avg}{sim_suffix}"

        if mq135 is not None:
            pct1 = f"{float(mq135_pct):.1f}% rel" if mq135_pct is not None else "rel N/A"
            mx = f", Peak: {stats['max_mq135']}/4095" if stats.get("max_mq135") is not None else ""
            mq135_line = f"{mq135}/4095 ({pct1}, Uncalibrated{mx})"
        else:
            mq135_line = "UNAVAILABLE"

        if mq2 is not None:
            pct2 = f"{float(mq2_pct):.1f}% rel" if mq2_pct is not None else "rel N/A"
            mx2 = f", Peak: {stats['max_mq2']}/4095" if stats.get("max_mq2") is not None else ""
            mq2_line = f"{mq2}/4095 ({pct2}, Uncalibrated{mx2})"
        else:
            mq2_line = "UNAVAILABLE (Not connected / Unverified)"

        motion_txt = "Detected" if state.get("motion_detected") else "No Motion"
        last_mot = _format_last_seen_ist(stats.get("last_motion_ts"), tz_name)
        pir_line = f"{motion_txt} (Last: {last_mot} | 5m Events: {stats.get('motion_events', 0)})"

        led_color = str(state.get("led_color") or "GREEN").upper()
        tag = "SIMULATED" if is_sim else "COMMANDED"
        led_green_line = f"{'ON' if led_color == 'GREEN' else 'OFF'} ({tag})"
        led_yellow_line = f"{'ON' if led_color == 'YELLOW' else 'OFF'} ({tag})"
        led_red_line = f"{'ON' if led_color == 'RED' else 'OFF'} ({tag})"
        buz_line = f"Laptop Speaker: {state.get('buzzer_mode') or 'OFF'}"

    if is_sim:
        fan_line = f"SIMULATED {'ON' if state.get('fan_on') else 'OFF'}"
    elif not uno_ok:
        fan_line = "HARDWARE UNAVAILABLE (UNO Disconnected)"
    elif state.get("actuator_locked", True):
        fan_line = "HARDWARE LOCKED OFF"
    else:
        fan_line = f"{'COMMANDED ON' if state.get('relay_commanded') else 'COMMANDED OFF'} (Physical feedback unavailable - No D2)"

    light_line = (
        f"{'ON' if state.get('light_on') else 'OFF'} ({'AUTO' if state.get('light_auto', True) else 'MANUAL'})"
        if (esp_ok or is_sim)
        else "UNVERIFIED (ESP32 OFFLINE)"
    )

    health = state.get("sensor_health", {}) or {}
    fault_names = [k for k, info in health.items() if not info.get("ok", True)]
    fault_str = (", Faults: " + ", ".join(fault_names)) if fault_names else ""
    missed_note = f"\nQueued while offline: {missed_reports} report slot(s) passed." if missed_reports > 0 else ""

    text = (
        f"{header_icon} JARVIS AI — ROOM REPORT\n"
        f"📍 Location: {state.get('location_id') or 'NODE_01 (Room 1)'}\n"
        f"📅 Date: {now_ist.strftime('%d-%b-%Y')}\n"
        f"🕐 Time: {now_ist.strftime('%I:%M %p IST')}\n"
        f"🌡 Temperature: {temp_line}\n"
        f"💧 Humidity: {hum_line}\n"
        f"🌫 MQ135 response: {mq135_line}\n"
        f"💨 MQ2 response: {mq2_line}\n"
        f"🚶 Motion status: {pir_line}\n"
        f"🌀 Fan commanded state: {fan_line}\n"
        f"💡 Lighting state: {light_line}\n"
        f"🟢 Green LED: {led_green_line}\n"
        f"🟡 Yellow LED: {led_yellow_line}\n"
        f"🔴 Red LED: {led_red_line}\n"
        f"🔊 Buzzer state: {buz_line}\n"
        f"🖥 ESP32 connectivity: {'Connected' if esp_ok else 'OFFLINE'}\n"
        f"🔌 Arduino UNO connectivity: {'Connected' if uno_ok else 'OFFLINE'}\n"
        f"🤖 JARVIS availability: ONLINE (Local Ready)\n"
        f"⚙ Operating mode: {mode.upper()}\n"
        f"📊 Calibration status: UNCALIBRATED (Raw ADC / mV only — no fake AQI/ppm)\n"
        f"⚠ Active alerts: {unacked} ({overall}{fault_str}){missed_note}"
    )
    return {
        "bucket": current_5min_bucket(now_ist),
        "generated_at_ist": now_ist.strftime("%d-%b-%Y %I:%M:%S %p IST"),
        "next_report_ist": next_5min_slot_iso(now_ist),
        "stats": stats,
        "text": text,
        "overall": overall,
        "banner_icon": header_icon,
    }


def generate_daily_summary_report(
    db: Database,
    state: dict[str, Any],
    *,
    now_utc: datetime | None = None,
    tz_name: str = "Asia/Kolkata",
) -> str:
    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    now_ist = get_ist_now(now_dt, tz_name)
    start_day_utc = now_ist.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    stats = db.get_stats_since(start_day_utc.isoformat(), mode=str(state.get("mode", "hardware")))
    icon, _ = _select_report_banner(state, int(state.get("unacked_alerts") or 0))
    return (
        f"{icon} JARVIS AI — TODAY'S ENVIRONMENTAL SUMMARY\n"
        f"📍 Location: {state.get('location_id') or 'NODE_01 (Room 1)'}\n"
        f"📅 Date: {now_ist.strftime('%d-%b-%Y')} | Samples: {stats['count']}\n"
        f"🌡 Temp Avg/Min/Max: {_fmt_zero_safe(stats['avg_temp'])} / {_fmt_zero_safe(stats['min_temp'])} / {_fmt_zero_safe(stats['max_temp'])} °C\n"
        f"💧 Avg Humidity: {_fmt_zero_safe(stats['avg_hum'], ' %')}\n"
        f"🌫 Peak MQ-135 (Uncal): {_fmt_zero_safe(stats['max_mq135'], '/4095')}\n"
        f"💨 Peak MQ-2 (Uncal): {_fmt_zero_safe(stats['max_mq2'], '/4095')}\n"
        f"🚶 Motion Events Today: {stats.get('motion_events', 0)}"
    )
