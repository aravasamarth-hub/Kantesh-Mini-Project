"""Modular deterministic SmartRoom hardware, OLED, tri-LED, sensor, and Telegram dispatcher."""

from __future__ import annotations

from typing import Any

from backend.database.db import Database
from backend.services.room_controller import RoomController
from voice_assistant.command_parser import ParsedCommand
from voice_assistant.report_generator import _format_last_seen_ist, generate_daily_summary_report


def _fmt_dur(secs: int) -> str:
    if secs % 60 == 0:
        m = secs // 60
        return f"{m} minute{'s' if m != 1 else ''}"
    return f"{secs} seconds"


def handle_extended_room_intent(
    parsed: ParsedCommand,
    controller: RoomController,
    db: Database,
    assistant: Any,
    eff_lang: str,
    addr: str,
    user: str,
    detailed: bool,
) -> tuple[str | None, str | None, str | None]:
    """Handle Phase 6-12 intents cleanly without bloating routes.py. Returns (reply, action_taken, ui_action)."""
    state = controller.get_public_state()
    intent = parsed.intent

    if intent == "negated_blocked":
        return assistant.format_sensor_or_action_reply("negated_blocked", eff_lang, state, addr), "negation_blocked", None

    if intent == "emergency_ack":
        controller.acknowledge_emergency(actor=f"voice:{user}")
        return assistant.format_sensor_or_action_reply("emergency_ack", eff_lang, state, addr), "emergency=acknowledged", None

    if intent == "send_report_phone":
        res = controller.run_scheduled_report_tick(force=True)
        if res.get("sent"):
            return f"Sent the latest SmartRoom environmental report to your Telegram phone app, {addr}.", "telegram=sent", None
        reason = res.get("reason", "unknown")
        if "disabled" in reason:
            return f"Telegram notifications are disabled or not configured yet in .env, {addr}. Run scripts/setup_telegram.py to connect your phone.", "telegram=not_configured", None
        return f"Internet appears offline, {addr}; I queued the report and will deliver a summary automatically when reconnected.", "telegram=queued", None

    if intent == "telegram_pause_routine":
        controller.notifier.set_routine_paused(True)
        return f"Paused routine 5-minute Telegram reports, {addr}. Emergency safety warnings remain active at all times.", "telegram=routine_paused", None

    if intent == "telegram_resume_routine":
        controller.notifier.set_routine_paused(False)
        return f"Resumed scheduled 5-minute IST Telegram reports, {addr}.", "telegram=routine_resumed", None

    if intent == "telegram_today_summary":
        summary_txt = generate_daily_summary_report(db, state, tz_name=controller.settings.report_timezone)
        if controller.notifier.is_enabled():
            res = controller.notifier.send_message_sync(summary_txt, category="daily_summary", severity="info", queue_on_failure=True)
            note = "sent to Telegram" if res.get("ok") else "queued for Telegram"
            return f"Generated today's summary ({note}), {addr}: {summary_txt.splitlines()[2]} | {summary_txt.splitlines()[3]}", "telegram=summary", None
        return f"Today's summary (local only — Telegram unconfigured), {addr}: {summary_txt.splitlines()[2]} | {summary_txt.splitlines()[3]}", "report=summary", None

    if intent == "show_alerts":
        unacked = db.get_alerts(limit=10, only_unacked=True)
        if not unacked:
            return f"There are zero active unacknowledged alerts, {addr}.", "alerts=none", "show_alerts"
        top = unacked[0]
        return f"There {'is' if len(unacked)==1 else 'are'} {len(unacked)} active alert(s), {addr}. Latest: {top['message']}", f"alerts={len(unacked)}", "show_alerts"

    if intent == "query_last_motion":
        stats = db.get_stats_since("1970-01-01T00:00:00+00:00", mode=controller.mode)
        ts = stats.get("last_motion_ts")
        if not ts:
            return f"No PIR motion event has been recorded yet in SQLite history, {addr}.", None, None
        return f"The last recorded PIR motion was at {_format_last_seen_ist(ts, controller.settings.report_timezone)}, {addr}.", None, None

    if intent in ("query_mq2", "query_mq135", "query_esp32_status", "query_arduino_status", "query_lights_status"):
        return assistant.format_sensor_or_action_reply(intent, eff_lang, state, addr, detailed=detailed), None, None

    if intent in ("oled_on", "oled_off", "oled_prev", "oled_next", "oled_auto", "oled_page_0", "oled_page_1", "oled_page_2", "oled_page_3", "oled_page_4"):
        # Note: ESP32 firmware Page 0=Env, 1=Air, 2=Motion, 3=Fan, 4=System; UI maps page 0..4 directly
        page_idx = None
        if intent.startswith("oled_page_"):
            raw_p = int(intent.rsplit("_", 1)[-1])
            page_idx = {1: 2, 2: 1}.get(raw_p, raw_p)
            act = "page"
        else:
            act = intent.split("_", 1)[1]
        try:
            new_state = controller.set_oled_control(act, page_idx, actor=f"voice:{user}")
            return assistant.format_sensor_or_action_reply(intent, eff_lang, new_state, addr), f"oled={intent}", None
        except RuntimeError as exc:
            return f"OLED command unsupported on current firmware, {addr}: {exc}", "oled=unsupported", None
        except ConnectionError:
            return assistant.format_sensor_or_action_reply(intent, eff_lang, state, addr), "oled=offline", None

    if intent in ("buzzer_on", "buzzer_off", "buzzer_silence", "buzzer_test", "buzzer_beep1", "buzzer_beep4", "buzzer_auto"):
        act_map = {
            "buzzer_on": "on",
            "buzzer_off": "off",
            "buzzer_silence": "silence",
            "buzzer_test": "beep3",
            "buzzer_beep1": "beep1",
            "buzzer_beep4": "beep4",
            "buzzer_auto": "auto",
        }
        try:
            new_state = controller.set_buzzer_control(act_map[intent], actor=f"voice:{user}")
            return assistant.format_sensor_or_action_reply(intent, eff_lang, new_state, addr), f"buzzer={act_map[intent]}", None
        except (ConnectionError, RuntimeError) as exc:
            return f"Cannot control buzzer right now, {addr}: {exc}", "buzzer=error", None

    if intent.startswith(("led_green_", "led_yellow_", "led_red_", "led_all_")):
        _, ch, act = intent.split("_", 2)
        try:
            new_state = controller.set_led_channel(ch, act, actor=f"voice:{user}")
            return assistant.format_sensor_or_action_reply(intent, eff_lang, new_state, addr), f"led_{ch}={act}", None
        except ValueError as exc:
            return f"Cannot change {ch} LED right now, {addr}: {exc}", f"led_{ch}=blocked", None
        except RuntimeError as exc:
            return f"Cannot change {ch} LED yet, {addr}: {exc}", f"led_{ch}=unsupported", None
        except ConnectionError:
            return assistant.format_sensor_or_action_reply(intent, eff_lang, state, addr), f"led_{ch}=offline", None

    if intent in ("led_green", "led_yellow", "led_red", "test_led_green", "test_led_yellow", "test_led_red"):
        if "green" in intent:
            ch = "green"
        else:
            ch = "yellow" if "yellow" in intent else "red"
        act = "test" if intent.startswith("test_") else "on"
        try:
            new_state = controller.set_led_channel(ch, act, actor=f"voice:{user}")
            return assistant.format_sensor_or_action_reply(intent, eff_lang, new_state, addr), f"led={ch}_{act}", None
        except (ValueError, RuntimeError) as exc:
            return f"Cannot change {ch} LED right now, {addr}: {exc}", "led=blocked", None
        except ConnectionError:
            return assistant.format_sensor_or_action_reply(intent, eff_lang, state, addr), "led=offline", None

    return None, None, None
