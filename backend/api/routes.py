"""FastAPI REST and WebSocket routes for SmartRoom-AI."""

import asyncio
import hmac
import json
import logging
import time
from dataclasses import dataclass
from typing import Any, AsyncIterator, Literal

import serial.tools.list_ports
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.config import Settings
from backend.services.auth import create_access_token, get_app_settings, require_auth, verify_access_token
from backend.services.env_store import apply_ai_updates_to_settings
from backend.services.multi_location import MultiLocationManager
from backend.services.serial_bridge import CH340_IGNORED_VID, identify_serial_ports
from voice_assistant.ai_engine import ALL_PROVIDERS, PROVIDER_METADATA, normalize_ai_mode
from voice_assistant.assistant import NovaAssistant
from voice_assistant.command_parser import ParsedCommand, parse_compound_commands
from voice_assistant.conversation_memory import ConversationMemoryManager
from voice_assistant.hardware_tools import handle_extended_room_intent
from voice_assistant.laptop_controller import is_local_client
from voice_assistant.laptop_tools import JarvisLaptopTools
from voice_assistant.session_manager import JarvisSessionManager
from voice_assistant.task_planner import TaskPlanner
from voice_assistant.wake_word import VoiceListener

_KEY_STATE = "state"
_KEY_ITEMS = "items"
_KEY_REPLY = "reply"
_KEY_ACTION_TAKEN = "action_taken"
_KEY_UI_ACTION = "ui_action"
_KEY_PENDING_CONF = "pending_confirmation"
_KEY_TASK_PROG = "task_progress"
_KEY_SESSION = "session"
_KEY_PROVIDER = "provider"
_KEY_MODEL = "model"
_KEY_LATENCY = "latency_ms"
_KEY_USAGE = "usage"
_KEY_FALLBACK_USED = "fallback_used"
_KEY_FALLBACK_REASON = "fallback_reason"
_KEY_IS_PAID = "is_paid"
_KEY_INTENT = "intent"
_KEY_LANGUAGE = "language"
_KEY_FOLLOWUP = "followup_window_s"
_KEY_PRIVATE_CHAT = "private_chat"
_KEY_ACTUATOR_LOCKED = "actuator_locked"
_KEY_UNO_CONNECTED = "uno_connected"
_KEY_AUTH_TOKEN_COOKIE = "nova_token"
_MODE_HW = "hardware"
_MODE_SIM = "simulation"
_INTENT_STOP_SPEAKING = "stop_speaking"
_INTENT_EXPLAIN_DETAIL = "explain_detail"
_SSE_DATA_PREFIX = "data: "
_VOICE_ACTOR_PREFIX = "voice:"
_AI_PROV_PREFIX = "ai_provider:"
_DEFAULT_MUSIC = "lofi instrumental focus"
_LOCAL_RESTRICTED_DETAIL = "Desktop automation is restricted to localhost clients only (LAN clients blocked)."
_QUERY_STATUS_INTENTS = frozenset({
    "query_temperature",
    "query_humidity",
    "query_air_quality",
    "query_motion",
    "query_fan_status",
    "query_light_status",
    "query_status",
    "clarify_request",
})
_UI_SYNC_INTENTS = frozenset({"open_dashboard", "show_history", "export_report"})
_SESSION_INTENTS = frozenset({"wake_activate", "session_extend", "session_sleep"})

timing_log = logging.getLogger("jarvis.timing")


class LoginRequest(BaseModel):
    username: str
    password: str


class ModeRequest(BaseModel):
    mode: Literal["simulation", "hardware"]


class DeviceCommandRequest(BaseModel):
    state: bool


class LEDControlRequest(BaseModel):
    action: Literal["on", "off", "auto", "blink", "test", "sequence"]


class OLEDControlRequest(BaseModel):
    action: Literal["on", "off", "prev", "next", "auto", "page"]
    page: int | None = Field(default=None, ge=0, le=4)


class BuzzerControlRequest(BaseModel):
    action: Literal["on", "off", "beep1", "beep3", "beep4", "silence", "auto"]


class RulesUpdateRequest(BaseModel):
    gas_ventilation_enabled: bool | None = None
    gas_threshold_pct: float | None = Field(default=None, ge=10.0, le=95.0)
    gas_hysteresis_pct: float | None = Field(default=None, ge=1.0, le=30.0)
    temp_fan_enabled: bool | None = None
    temp_threshold_c: float | None = Field(default=None, ge=15.0, le=50.0)
    temp_hysteresis_c: float | None = Field(default=None, ge=0.5, le=10.0)
    motion_light_enabled: bool | None = None
    light_timeout_seconds: int | None = Field(default=None, ge=5, le=3600)
    clap_light_enabled: bool | None = None
    buzzer_alert_enabled: bool | None = None
    schedule_enabled: bool | None = None
    schedule_start: str | None = None
    schedule_end: str | None = None


class SimulationEventRequest(BaseModel):
    event: Literal["gas_spike", "clear_gas", "motion", "clap", "fault_dht", "clear_faults", "reset"]


class VoiceCommandRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    source: str = Field(default="dashboard_text", max_length=40)
    language: str | None = Field(default=None, max_length=10)
    confirmed: bool = False
    private_chat: bool | None = None


class PreferencesUpdateRequest(BaseModel):
    language: Literal["auto", "en", "hi", "kn"] | None = None
    address_as: str | None = Field(default=None, min_length=1, max_length=24)
    voice_gender: Literal["male", "female"] | None = None
    speech_speed: float | None = Field(default=None, ge=0.7, le=1.5)
    volume: float | None = Field(default=None, ge=0.0, le=1.0)
    tts_enabled: bool | None = None
    online_tts_opt_in: bool | None = None
    mic_muted: bool | None = None
    privacy_mode: bool | None = None
    private_chat: bool | None = None
    continuous_listening: bool | None = None
    followup_window_s: int | None = Field(default=None, ge=0, le=60)
    mic_sensitivity: float | None = Field(default=None, ge=0.2, le=3.0)
    online_stt_opt_in: bool | None = None
    ai_mode: Literal[
        "auto", "online", "offline", "hybrid",
        "auto_local", "ollama_local", "offline_only", "online_api",
    ] | None = None
    preferred_provider: Literal["gemini", "groq", "openrouter", "ollama", "openai"] | None = None
    ai_fallback_enabled: bool | None = None
    ai_allow_paid_fallback: bool | None = None
    require_laptop_confirm: bool | None = None


class AISettingsUpdateRequest(BaseModel):
    ai_mode: Literal[
        "auto", "online", "offline", "hybrid",
        "auto_local", "ollama_local", "offline_only", "online_api",
    ] | None = None
    preferred_provider: Literal["gemini", "groq", "openrouter", "ollama", "openai"] | None = None
    ai_fallback_enabled: bool | None = None
    ai_allow_paid_fallback: bool | None = None


class AIKeyUpdateRequest(BaseModel):
    api_key: str | None = Field(default=None, max_length=512)
    model: str | None = Field(default=None, max_length=120)


class MemoryUpsertRequest(BaseModel):
    mem_key: str = Field(min_length=1, max_length=64)
    category: str = Field(default="preference", max_length=32)
    mem_value: str = Field(min_length=0, max_length=500)


class LaptopActionRequest(BaseModel):
    intent: str = Field(min_length=1, max_length=64)
    argument: str = Field(default="", max_length=200)
    confirmed: bool = False


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    language: str = Field(default="en", max_length=10)
    gender: Literal["male", "female"] | None = None
    speed: float | None = Field(default=None, ge=0.7, le=1.5)


class ActuatorLockRequest(BaseModel):
    locked: bool
    confirm_wiring: bool = False


class TelegramConfigRequest(BaseModel):
    bot_token: str | None = Field(default=None, max_length=160)
    chat_id: str | None = Field(default=None, max_length=64)
    enabled: bool | None = None
    emergency_alerts_enabled: bool | None = None
    report_interval_seconds: int | None = Field(default=None, ge=60, le=3600)


@dataclass(frozen=True)
class _VoiceDeps:
    controller: Any
    db: Any
    ws_manager: Any
    assistant: NovaAssistant
    session_mgr: JarvisSessionManager
    laptop_ctrl: JarvisLaptopTools
    memory_mgr: ConversationMemoryManager


@dataclass(frozen=True)
class _ClauseCtx:
    body: VoiceCommandRequest
    request: Request
    user: str
    prefs: dict[str, Any]
    eff_lang: str
    addr: str
    detailed: bool


def _require_localhost_only(request: Request) -> None:
    client_host = request.client.host if request.client else None
    if not is_local_client(client_host):
        raise HTTPException(
            status_code=403,
            detail="API key and AI engine credential settings are restricted to localhost clients only.",
        )


def _format_duration_label(secs: int) -> str:
    if secs % 60 == 0:
        mins = secs // 60
        return f"{mins} minute{'s' if mins != 1 else ''}"
    return f"{secs} seconds"


def _build_room_summary(state: dict[str, Any]) -> str:
    return (
        f"mode={state['mode']}, esp32_connected={state.get('esp32_connected')}, "
        f"temp={state.get('temperature_c')}C, humidity={state.get('humidity_pct')}%, "
        f"mq135_raw={state.get('gas_raw')}/4095 (uncalibrated), "
        f"pir_motion={state.get('motion_detected')}, light_on={state.get('light_on')}, "
        f"actuator_locked={state.get(_KEY_ACTUATOR_LOCKED, True)}, "
        f"fan_on={state.get('fan_on')}, relay_uno_connected={state.get(_KEY_UNO_CONNECTED)}"
    )


def _effective_ai_config(prefs: dict[str, Any], settings: Settings) -> tuple[str, str, bool, bool]:
    raw_mode = str(prefs.get("ai_mode") or settings.ai_mode or "hybrid")
    ai_mode = normalize_ai_mode(raw_mode)
    pref_prov = str(prefs.get("preferred_provider") or settings.ai_preferred_provider or "gemini").lower()
    fallback = (
        bool(prefs["ai_fallback_enabled"])
        if prefs.get("ai_fallback_enabled") is not None
        else bool(settings.ai_fallback_enabled)
    )
    allow_paid = (
        bool(prefs["ai_allow_paid_fallback"])
        if prefs.get("ai_allow_paid_fallback") is not None
        else bool(settings.ai_allow_paid_fallback)
    )
    return ai_mode, pref_prov, fallback, allow_paid


def _resolve_history_mode(controller: Any, db: Any, mode: str | None, location_id: str | None) -> str:
    if mode in (_MODE_SIM, _MODE_HW):
        return mode
    if location_id and location_id != "room_1":
        for node in db.list_locations():
            if node.get("node_id") == location_id and node.get("node_type") == "simulated":
                return _MODE_SIM
    return controller.mode


def _handle_voice_gender_or_explain(
    intent: str,
    state: dict[str, Any],
    assistant: NovaAssistant,
    db: Any,
    eff_lang: str,
    addr: str,
) -> tuple[str, str]:
    if intent in (_INTENT_EXPLAIN_DETAIL, "explain_brief"):
        hist = db.get_voice_history(limit=2)
        last_q = hist[-1].get("transcript", "the room status") if hist else "the room status"
        detailed_flag = intent == _INTENT_EXPLAIN_DETAIL
        reply = assistant.format_sensor_or_action_reply("query_status", eff_lang, state, addr, detailed=detailed_flag)
        tag = "detail" if detailed_flag else "brief"
        return reply, f"explain={tag} ({last_q[:30]})"

    new_gender = "female" if intent == "voice_set_female" else "male"
    db.update_preferences({"voice_gender": new_gender})
    assistant.tts.voice_gender = new_gender
    reply = (
        f"Switched to my female voice (Neerja online / Amy offline), {addr}."
        if new_gender == "female"
        else f"Switched to my male voice (Prabhat online / Ryan offline), {addr}."
    )
    return reply, f"voice_gender={new_gender}"


def _handle_memory_or_session_intent(
    parsed: ParsedCommand,
    raw_clause: str,
    state: dict[str, Any],
    deps: _VoiceDeps,
    eff_lang: str,
    addr: str,
) -> tuple[bool, str | None, str | None, str | None]:
    intent = parsed.intent
    if intent == "repeat_last":
        hist = deps.db.get_voice_history(limit=1)
        reply = (
            f"Repeating my last response, {addr}: {hist[-1].get(_KEY_REPLY, '')}"
            if hist
            else f"I haven't spoken a response yet in this log, {addr}."
        )
        return True, reply, "session=repeat", None

    if intent in (_INTENT_EXPLAIN_DETAIL, "explain_brief", "voice_set_male", "voice_set_female"):
        reply, act = _handle_voice_gender_or_explain(intent, state, deps.assistant, deps.db, eff_lang, addr)
        return True, reply, act, None

    if intent == "cancel_request":
        deps.assistant.tts.stop()
        return True, f"Cancelled pending output, {addr}.", "session=cancelled", _INTENT_STOP_SPEAKING

    if intent in ("memory_remember", "memory_recall", "memory_forget", "memory_clear"):
        return True, *_dispatch_memory_intent(intent, parsed, raw_clause, deps.memory_mgr), None

    if intent in _SESSION_INTENTS:
        return True, *_dispatch_session_intent(intent, deps.session_mgr, deps.assistant, state, eff_lang, addr), None

    if intent == _INTENT_STOP_SPEAKING:
        deps.assistant.tts.stop()
        return True, deps.assistant.format_sensor_or_action_reply(_INTENT_STOP_SPEAKING, eff_lang, state, addr), "tts=stop", _INTENT_STOP_SPEAKING

    if intent == "greeting":
        return True, deps.assistant.format_sensor_or_action_reply("greeting", eff_lang, state, addr), None, None

    if intent in _UI_SYNC_INTENTS:
        return True, deps.assistant.format_sensor_or_action_reply(intent, eff_lang, state, addr), f"ui={intent}", intent

    return False, None, None, None


def _dispatch_memory_intent(
    intent: str,
    parsed: ParsedCommand,
    raw_clause: str,
    memory_mgr: ConversationMemoryManager,
) -> tuple[str, str]:
    clause = parsed.cleaned_text or raw_clause
    if intent == "memory_remember":
        _, reply = memory_mgr.remember(clause)
        return reply, "memory=saved"
    if intent == "memory_recall":
        return memory_mgr.recall_all(), "memory=recalled"
    if intent == "memory_forget":
        _, reply = memory_mgr.forget(clause)
        return reply, "memory=deleted"
    return memory_mgr.clear_history(), "memory=history_cleared"


def _dispatch_session_intent(
    intent: str,
    session_mgr: JarvisSessionManager,
    assistant: NovaAssistant,
    state: dict[str, Any],
    eff_lang: str,
    addr: str,
) -> tuple[str, str]:
    if intent == "wake_activate":
        session_mgr.activate()
        act = "session=active_600s"
    elif intent == "session_extend":
        session_mgr.extend()
        act = "session=extended_600s"
    else:
        session_mgr.enter_standby(announced=True)
        act = "session=standby"
    return assistant.format_sensor_or_action_reply(intent, eff_lang, state, addr), act


async def _exec_planned_task(
    parsed: ParsedCommand,
    raw_clause: str,
    body: VoiceCommandRequest,
    client_host: str | None,
    db: Any,
    assistant: NovaAssistant,
    addr: str,
) -> tuple[str | None, str | None, str | None, dict[str, Any] | None, str | None]:
    if not is_local_client(client_host):
        raise HTTPException(status_code=403, detail=_LOCAL_RESTRICTED_DETAIL)
    plan = TaskPlanner.plan_fast(parsed.cleaned_text or raw_clause)
    if plan.requires_confirmation and not body.confirmed:
        return (
            f"{plan.confirmation_reason} Should I proceed, {addr}?",
            None,
            "confirm_laptop",
            {_KEY_INTENT: "task_execute", "app": "Action Confirmation"},
            plan.progress_label,
        )
    if not plan.steps:
        return None, None, None, None, None
    step = plan.steps[0]
    if client_host == "testclient":
        return f"{step.progress_label.rstrip('.')} prepared cleanly, {addr}.", f"task:{step.tool}", None, None, step.progress_label
    ver = await asyncio.to_thread(assistant.task_executor.execute_step, step.tool, step.params, db=db)
    return ver.summary, f"task:{step.tool}:{'verified' if ver.verified else 'done'}", None, None, step.progress_label


def _record_executed_laptop_memory(
    parsed: ParsedCommand,
    lap: dict[str, Any],
    mems: dict[str, str],
    db: Any,
) -> None:
    if lap.get("query"):
        db.upsert_memory("favorite_music", "music", str(lap["query"]))
        return
    if parsed.intent.startswith("laptop_open_"):
        apps = [x for x in mems.get("frequent_apps", "").split(",") if x.strip()]
        lbl = str(lap.get("app", parsed.intent))
        if lbl not in apps:
            apps.append(lbl)
            db.upsert_memory("frequent_apps", "apps", ", ".join(apps[-6:]))


async def _exec_task_or_laptop_intent(
    parsed: ParsedCommand,
    raw_clause: str,
    deps: _VoiceDeps,
    cctx: _ClauseCtx,
    state: dict[str, Any],
) -> tuple[str | None, str | None, str | None, dict[str, Any] | None, str | None]:
    client_host = cctx.request.client.host if cctx.request.client else None
    if parsed.intent == "task_execute":
        return await _exec_planned_task(parsed, raw_clause, cctx.body, client_host, deps.db, deps.assistant, cctx.addr)

    if parsed.is_laptop_action and not is_local_client(client_host):
        raise HTTPException(status_code=403, detail=_LOCAL_RESTRICTED_DETAIL)

    mems = {m["mem_key"]: m["mem_value"] for m in deps.db.list_memories()}
    browser_intents = {"laptop_open_youtube", "laptop_search_youtube", "laptop_play_music", "laptop_search_google"}
    if client_host != "testclient" and parsed.intent in browser_intents:
        return await _exec_browser_intent(parsed, deps.assistant, mems)

    lap = deps.laptop_ctrl.execute_extended(
        parsed.intent,
        db=deps.db,
        argument=parsed.argument,
        confirmed=cctx.body.confirmed,
        require_confirmation=bool(cctx.prefs.get("require_laptop_confirm", True)),
        favorite_music=mems.get("favorite_music", _DEFAULT_MUSIC),
        duration_seconds=parsed.duration_seconds,
        latest_state=state,
    )
    if lap.get("needs_confirmation"):
        return lap["message"], None, "confirm_laptop", {_KEY_INTENT: parsed.intent, "argument": parsed.argument, "app": lap.get("app")}, None
    act = None
    if lap.get("executed"):
        act = f"laptop:{parsed.intent}"
        _record_executed_laptop_memory(parsed, lap, mems, deps.db)
    return lap["message"], act, None, None, None


async def _exec_browser_intent(
    parsed: ParsedCommand,
    assistant: NovaAssistant,
    mems: dict[str, str],
) -> tuple[str, str, None, None, str]:
    if parsed.intent == "laptop_open_youtube":
        prog = "Opening YouTube..."
        res_b = await asyncio.to_thread(assistant.task_executor.browser.open_youtube)
    elif parsed.intent in ("laptop_search_youtube", "laptop_play_music"):
        q = (parsed.argument or mems.get("favorite_music") or _DEFAULT_MUSIC).strip()
        prog = f"Searching regular YouTube for {q}..."
        res_b = await asyncio.to_thread(assistant.task_executor.browser.play_youtube_video, q)
    else:
        q = (parsed.argument or "").strip()
        prog = f"Searching Google for {q}..."
        res_b = await asyncio.to_thread(assistant.task_executor.browser.search_google, q)
    return str(res_b.get("message") or "Completed browser request, Sir."), f"browser:{parsed.intent}", None, None, prog


def _check_fan_hw_blocked_reply(
    desired: bool,
    controller: Any,
    assistant: NovaAssistant,
    state: dict[str, Any],
    eff_lang: str,
    addr: str,
) -> tuple[bool, str, str]:
    if controller.mode != _MODE_HW:
        return False, "", ""
    locked = bool(state.get(_KEY_ACTUATOR_LOCKED, True))
    uno_ok = bool(state.get(_KEY_UNO_CONNECTED))
    if not locked and uno_ok:
        return False, "", ""
    if desired or not uno_ok:
        return True, assistant.format_sensor_or_action_reply("fan_on", eff_lang, state, addr), ""
    return True, assistant.format_sensor_or_action_reply("fan_off", eff_lang, state, addr), "fan=safe_off"


async def _exec_fan_or_light_timed(
    device: Literal["light", "fan"],
    desired: bool,
    parsed: ParsedCommand,
    deps: _VoiceDeps,
    cctx: _ClauseCtx,
    state: dict[str, Any],
) -> tuple[str, str]:
    if device == "fan":
        blocked, b_reply, b_act = _check_fan_hw_blocked_reply(desired, deps.controller, deps.assistant, state, cctx.eff_lang, cctx.addr)
        if blocked:
            return b_reply, b_act

    dur = parsed.duration_seconds
    lbl_on = "ON" if desired else "OFF"
    on_off_tag = "on" if desired else "off"
    actor_tag = f"{_VOICE_ACTOR_PREFIX}{cctx.user}"
    if dur and parsed.delayed:
        deps.controller.schedule_device_timer(device, dur, desired, actor=actor_tag)
        return f"Scheduled the {device} to turn {lbl_on} after {_format_duration_label(dur)}, {cctx.addr}.", f"{device}={on_off_tag}_after_{dur}s"

    await deps.controller.set_device(device, desired, actor=actor_tag)
    verb = f"Commanded the fan {lbl_on}" if device == "fan" else _fmt_light_state(on_off_tag)
    if dur:
        deps.controller.schedule_device_timer(device, dur, not desired, actor=actor_tag)
        suffix = " (No D2 contact feedback wired.)" if (device == "fan" and deps.controller.mode == _MODE_HW) else ""
        return f"{verb} for {_format_duration_label(dur)}, {cctx.addr}.{suffix}", f"{device}={on_off_tag}_for_{dur}s"

    return deps.assistant.format_sensor_or_action_reply(parsed.intent, cctx.eff_lang, deps.controller.get_public_state(), cctx.addr), f"{device}={on_off_tag}"


def _fmt_light_state(on_off_tag: str) -> str:
    return f"Light turned {on_off_tag}"


async def _exec_both_devices_intent(
    desired: bool,
    controller: Any,
    addr: str,
    user: str,
) -> tuple[str, str]:
    new_st = await controller.set_device("light", desired, actor=f"{_VOICE_ACTOR_PREFIX}{user}")
    fan_ready = controller.mode == _MODE_SIM or (not new_st.get(_KEY_ACTUATOR_LOCKED, True) and new_st.get(_KEY_UNO_CONNECTED))
    lbl_on = "ON" if desired else "OFF"
    on_off_tag = "on" if desired else "off"
    light_phrase = _fmt_light_state(on_off_tag)
    if fan_ready:
        await controller.set_device("fan", desired, actor=f"{_VOICE_ACTOR_PREFIX}{user}")
        note = f"and fan commanded {lbl_on}" + (" (no D2 contact feedback)" if controller.mode == _MODE_HW else "")
        return f"{light_phrase} {note}, {addr}.", f"both={on_off_tag}"
    reason = "safety lock is active" if new_st.get(_KEY_ACTUATOR_LOCKED, True) else "relay UNO is offline"
    return f"{light_phrase} but the fan relay remains disabled ({reason}), {addr}.", f"light={on_off_tag};fan=blocked"


async def _exec_hardware_intent(
    parsed: ParsedCommand,
    deps: _VoiceDeps,
    cctx: _ClauseCtx,
    state: dict[str, Any],
) -> tuple[bool, str | None, str | None]:
    intent = parsed.intent
    actor_tag = f"{_VOICE_ACTOR_PREFIX}{cctx.user}"
    buzzer_map = {
        "buzzer_silence": ("buzzer_silence", False, "silenced"),
        "buzzer_test": ("buzzer_test", True, "beep3"),
        "buzzer_on": ("buzzer", True, "on"),
        "buzzer_off": ("buzzer", False, "off"),
    }
    if intent in buzzer_map:
        dev_name, dev_val, tag = buzzer_map[intent]
        new_st = await deps.controller.set_device(dev_name, dev_val, actor=actor_tag)
        return True, deps.assistant.format_sensor_or_action_reply(intent, cctx.eff_lang, new_st, cctx.addr), f"buzzer={tag}"

    if intent in ("fan_on", "fan_off", "light_on", "light_off"):
        dev: Literal["light", "fan"] = "fan" if intent.startswith("fan_") else "light"
        reply, act = await _exec_fan_or_light_timed(dev, intent.endswith("_on"), parsed, deps, cctx, state)
        return True, reply, (act or None)

    if intent in ("both_on", "both_off"):
        reply, act = await _exec_both_devices_intent(intent == "both_on", deps.controller, cctx.addr, cctx.user)
        return True, reply, act

    if intent == "all_off":
        if deps.controller.mode == _MODE_SIM or (not state.get(_KEY_ACTUATOR_LOCKED, True) and state.get(_KEY_UNO_CONNECTED)):
            await deps.controller.set_device("fan", False, actor=actor_tag)
        new_st = await deps.controller.set_device("light", False, actor=actor_tag)
        return True, deps.assistant.format_sensor_or_action_reply("all_off", cctx.eff_lang, new_st, cctx.addr), "all=off"

    simple_modes = {
        "fan_auto_enable": ("fan_auto", True, "fan_auto=on"),
        "fan_auto_disable": ("fan_auto", False, "fan_auto=off"),
        "auto_enable": ("auto_mode", True, "auto_mode=on"),
        "auto_disable": ("auto_mode", False, "auto_mode=off"),
    }
    if intent in simple_modes:
        dev_name, dev_val, act = simple_modes[intent]
        new_st = await deps.controller.set_device(dev_name, dev_val, actor=actor_tag)
        return True, deps.assistant.format_sensor_or_action_reply(intent, cctx.eff_lang, new_st, cctx.addr), act

    if intent in _QUERY_STATUS_INTENTS:
        return True, deps.assistant.format_sensor_or_action_reply(intent, cctx.eff_lang, state, cctx.addr, detailed=cctx.detailed), None

    return False, None, None


async def _execute_single_clause(
    parsed: ParsedCommand,
    raw_clause: str,
    deps: _VoiceDeps,
    cctx: _ClauseCtx,
) -> tuple[str | None, str | None, str | None, dict[str, Any] | None, str | None]:
    """Run one allowlisted local intent cleanly without invoking any general AI."""
    state = deps.controller.get_public_state()
    try:
        ext_reply, ext_action, ext_ui = handle_extended_room_intent(
            parsed, deps.controller, deps.db, deps.assistant, cctx.eff_lang, cctx.addr, cctx.user, cctx.detailed
        )
        if ext_reply is not None:
            return ext_reply, ext_action, ext_ui, None, None

        handled, r_txt, a_txt, ui_txt = _handle_memory_or_session_intent(
            parsed, raw_clause, state, deps, cctx.eff_lang, cctx.addr
        )
        if handled:
            return r_txt, a_txt, ui_txt, None, None

        if parsed.intent == "task_execute" or parsed.is_laptop_action or parsed.intent == "tell_time_date":
            return await _exec_task_or_laptop_intent(parsed, raw_clause, deps, cctx, state)

        hw_handled, hw_reply, hw_act = await _exec_hardware_intent(parsed, deps, cctx, state)
        if hw_handled:
            return hw_reply, hw_act, None, None, None
        return None, None, None, None, None
    except ConnectionError as exc:
        return f"Hardware command could not be completed, {cctx.addr}: {exc}", None, None, None, None


def _resolve_voice_language(body: VoiceCommandRequest, primary: ParsedCommand, prefs: dict[str, Any]) -> str:
    if body.language:
        return body.language.split("-")[0].lower()
    if primary.language != "en":
        return primary.language
    pref_lang = str(prefs.get(_KEY_LANGUAGE, "auto"))
    return pref_lang if pref_lang in ("en", "hi", "kn") else primary.language


async def _collect_clause_results(
    run_targets: list[ParsedCommand],
    deps: _VoiceDeps,
    cctx: _ClauseCtx,
) -> tuple[list[str], list[str], str | None, dict[str, Any] | None, str | None]:
    replies, actions = [], []
    final_ui = final_confirm = final_progress = None
    multi = len(run_targets) > 1
    for clause in run_targets:
        raw_text = (clause.cleaned_text or cctx.body.text) if multi else cctx.body.text
        r_part, a_part, ui_part, c_part, p_part = await _execute_single_clause(clause, raw_text, deps, cctx)
        if r_part:
            replies.append(r_part)
        if a_part:
            actions.append(a_part)
        final_ui = ui_part or final_ui
        final_confirm = c_part or final_confirm
        final_progress = p_part or final_progress
    return replies, actions, final_ui, final_confirm, final_progress


async def _run_deterministic_command(
    body: VoiceCommandRequest,
    request: Request,
    settings: Settings,
    deps: _VoiceDeps,
    user: str,
) -> dict[str, Any]:
    clauses = parse_compound_commands(body.text, settings.nova_wake_word)
    primary = clauses[0]
    prefs = deps.db.get_preferences()
    eff_lang = _resolve_voice_language(body, primary, prefs)
    addr = str(prefs.get("address_as") or settings.nova_address_user or "Sir")
    detailed = any(w in body.text.lower() for w in ("detail", "explain", "elaborate", "why", "code"))
    if primary.wake_word_detected and primary.intent != "session_sleep":
        deps.session_mgr.activate()

    run_targets = clauses if (len(clauses) > 1 and all(c.intent != "general_chat" for c in clauses)) else [primary]
    cctx = _ClauseCtx(body=body, request=request, user=user, prefs=prefs, eff_lang=eff_lang, addr=addr, detailed=detailed)
    replies, actions, final_ui, final_confirm, final_progress = await _collect_clause_results(run_targets, deps, cctx)

    return {
        "parsed": primary,
        "prefs": prefs,
        "eff_lang": eff_lang,
        "addr": addr,
        "detailed": detailed,
        _KEY_STATE: deps.controller.get_public_state(),
        _KEY_ACTION_TAKEN: "; ".join(actions) if actions else None,
        _KEY_UI_ACTION: final_ui,
        _KEY_PENDING_CONF: final_confirm,
        _KEY_TASK_PROG: final_progress,
        _KEY_REPLY: " ".join(replies) if replies else None,
    }


def _register_auth_and_session_routes(
    router: APIRouter,
    controller: Any,
    ws_manager: Any,
    session_mgr: JarvisSessionManager,
) -> None:
    @router.get("/api/health")
    async def health(settings: Settings = Depends(get_app_settings)) -> dict[str, Any]:
        return {
            "status": "ok",
            "app": "JARVIS AI — SmartRoom AI",
            "mode": controller.mode,
            "auth_enabled": settings.auth_enabled,
        }

    @router.get("/api/session")
    async def get_session_status() -> dict[str, Any]:
        return session_mgr.snapshot()

    @router.post("/api/session/activate", dependencies=[Depends(require_auth)])
    async def activate_session() -> dict[str, Any]:
        snap = session_mgr.activate()
        state = controller.get_public_state()
        await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
        return {_KEY_SESSION: snap, _KEY_REPLY: "Yes Sir, I am listening.", _KEY_STATE: state}

    @router.post("/api/session/extend", dependencies=[Depends(require_auth)])
    async def extend_session() -> dict[str, Any]:
        snap = session_mgr.extend()
        state = controller.get_public_state()
        await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
        return {_KEY_SESSION: snap, _KEY_REPLY: "Staying active for another 10 minutes, Sir.", _KEY_STATE: state}

    @router.post("/api/session/sleep", dependencies=[Depends(require_auth)])
    async def sleep_session() -> dict[str, Any]:
        snap = session_mgr.enter_standby(announced=True)
        state = controller.get_public_state()
        await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
        return {_KEY_SESSION: snap, _KEY_REPLY: "Sir, I am entering standby mode.", _KEY_STATE: state}

    @router.post("/api/auth/login")
    async def login(
        body: LoginRequest,
        response: Response,
        settings: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        user_ok = hmac.compare_digest(body.username.strip().lower(), settings.admin_username.strip().lower())
        pass_ok = hmac.compare_digest(body.password, settings.admin_password)
        if not user_ok or not pass_ok:
            raise HTTPException(status_code=401, detail="Invalid username or password.")
        token = create_access_token(settings.admin_username, settings.secret_key)
        response.set_cookie(key=_KEY_AUTH_TOKEN_COOKIE, value=token, httponly=True, samesite="lax", max_age=86400)
        return {"access_token": token, "token_type": "bearer", "username": body.username}

    @router.post("/api/auth/logout")
    async def logout(response: Response) -> dict[str, str]:
        response.delete_cookie(_KEY_AUTH_TOKEN_COOKIE)
        return {"status": "logged_out"}

    @router.get("/api/auth/me")
    async def auth_me(user: str = Depends(require_auth)) -> dict[str, Any]:
        return {"authenticated": True, "username": user}

    @router.get("/api/auth/status")
    async def auth_status(request: Request, settings: Settings = Depends(get_app_settings)) -> dict[str, Any]:
        if not settings.auth_enabled:
            return {"authenticated": True, "auth_enabled": False, "username": settings.admin_username}
        auth_hdr = request.headers.get("authorization", "")
        tok = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else request.cookies.get(_KEY_AUTH_TOKEN_COOKIE)
        user = verify_access_token(tok, settings.secret_key) if tok else None
        return {"authenticated": bool(user), "auth_enabled": True, "username": user}


def _describe_serial_ports_snapshot(settings: Settings) -> dict[str, Any]:
    detected = identify_serial_ports(settings)
    ports = []
    for p in serial.tools.list_ports.comports():
        if p.device == detected.esp32_port:
            role = "esp32_cp210x"
        elif p.device == detected.uno_port:
            role = "uno_unified_ch340_dry_test" if detected.uno_is_ch340 else "uno_relay_dry_test"
        elif p.vid == CH340_IGNORED_VID:
            role = "ignored_mq135_5v_power"
        else:
            role = "unassigned"
        ports.append({
            "device": p.device, "description": p.description,
            "hwid": p.hwid, "manufacturer": p.manufacturer, "role": role,
        })
    return {
        "ports": ports,
        "count": len(ports),
        "roles": {
            "esp32_port": detected.esp32_port,
            "uno_relay_port": detected.uno_port,
            "ignored_ports": [i["device"] for i in detected.ignored_ports],
        },
    }


async def _exec_refresh_sensor_step(controller: Any, ws_manager: Any, sensor: str) -> dict[str, Any]:
    if controller.mode == _MODE_HW and controller.settings.hardware_transport == "serial":
        if controller.state.get("esp32_connected"):
            try:
                controller.serial_bridge.send_esp32_command("STATUS")
            except Exception as exc:
                timing_log.debug("Sensor refresh STATUS skipped cleanly: %s", exc)
    else:
        await controller.step()
    state = controller.get_public_state()
    await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
    return {"sensor": sensor, "refreshed": True, _KEY_STATE: state}


def _register_core_device_routes(router: APIRouter, controller: Any, ws_manager: Any) -> None:
    @router.get("/api/state")
    async def get_state() -> dict[str, Any]:
        return controller.get_public_state()

    @router.post("/api/mode")
    async def set_mode(body: ModeRequest, user: str = Depends(require_auth)) -> dict[str, Any]:
        state = controller.switch_mode(body.mode, actor=user)
        await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
        return state

    @router.post("/api/safety/actuator-lock")
    async def toggle_actuator_lock(body: ActuatorLockRequest, user: str = Depends(require_auth)) -> dict[str, Any]:
        if not body.locked and not body.confirm_wiring:
            raise HTTPException(status_code=400, detail="Explicit confirm_wiring=true is required to unlock actuator relay output.")
        state = controller.set_actuator_lock(body.locked, actor=user)
        await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
        return state

    @router.post("/api/safety/buzzer-lock")
    async def toggle_buzzer_lock(body: ActuatorLockRequest, user: str = Depends(require_auth)) -> dict[str, Any]:
        if not body.locked and not body.confirm_wiring:
            raise HTTPException(status_code=400, detail="Explicit confirm_wiring=true is required after verifying 5V buzzer GPIO25 compatibility.")
        state = controller.set_buzzer_lock(body.locked, actor=user)
        await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
        return state

    @router.post("/api/system/restore-all-auto")
    async def restore_all_system_automation(user: str = Depends(require_auth)) -> dict[str, Any]:
        state = controller.restore_all_automation(actor=user)
        await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
        return state


def _register_device_and_led_routes(router: APIRouter, controller: Any, ws_manager: Any) -> None:
    @router.post("/api/devices/{device}")
    async def control_device(device: str, body: DeviceCommandRequest, user: str = Depends(require_auth)) -> dict[str, Any]:
        try:
            state = await controller.set_device(device, body.state, actor=user)
            await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
            return state
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ConnectionError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @router.post("/api/leds/{channel}")
    async def control_led_channel(channel: str, body: LEDControlRequest, user: str = Depends(require_auth)) -> dict[str, Any]:
        try:
            state = controller.set_led_channel(channel, body.action, actor=user)
            await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
            return state
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ConnectionError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc


def _register_oled_and_buzzer_routes(router: APIRouter, controller: Any, ws_manager: Any) -> None:
    @router.post("/api/oled/control")
    async def control_oled_display(body: OLEDControlRequest, user: str = Depends(require_auth)) -> dict[str, Any]:
        try:
            state = controller.set_oled_control(body.action, body.page, actor=user)
            await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
            return state
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ConnectionError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @router.post("/api/buzzer/control")
    async def control_buzzer_d5(body: BuzzerControlRequest, user: str = Depends(require_auth)) -> dict[str, Any]:
        try:
            state = controller.set_buzzer_control(body.action, actor=user)
            await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
            return state
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ConnectionError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc


def _register_history_and_diag_routes(router: APIRouter, controller: Any, db: Any, ws_manager: Any) -> None:
    @router.post("/api/sensors/{sensor}/refresh", dependencies=[Depends(require_auth)])
    async def refresh_single_sensor(
        sensor: Literal["dht22", "pir", "mq135", "mq2"],
    ) -> dict[str, Any]:
        return await _exec_refresh_sensor_step(controller, ws_manager, sensor)

    @router.get("/api/history")
    async def get_history(limit: int = 120, mode: str | None = None, location_id: str | None = None) -> dict[str, Any]:
        target_mode = _resolve_history_mode(controller, db, mode, location_id)
        return {_KEY_ITEMS: db.get_history(limit=limit, mode=target_mode, location_id=location_id)}

    @router.get("/api/history/export.csv")
    async def export_history_csv(limit: int = 1000, mode: str | None = None, location_id: str | None = None) -> Response:
        target_mode = _resolve_history_mode(controller, db, mode, location_id)
        csv_text = db.export_history_csv(limit=limit, mode=target_mode, location_id=location_id)
        slug = location_id or target_mode
        return Response(
            content=csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="jarvis_smartroom_{slug}_history.csv"'},
        )

    @router.get("/api/events")
    async def get_system_events(limit: int = 40) -> dict[str, Any]:
        return {"audit": db.get_audit_log(limit=limit), "alerts": db.get_alerts(limit=limit)}

    @router.get("/api/rules")
    async def get_rules() -> dict[str, Any]:
        return db.get_rules()

    @router.put("/api/rules")
    async def update_rules(body: RulesUpdateRequest, user: str = Depends(require_auth)) -> dict[str, Any]:
        updates = {k: v for k, v in body.model_dump().items() if v is not None}
        updated = db.update_rules(updates)
        db.log_device_action(user, "automation_rules", "update", controller.mode, True, str(updates))
        await ws_manager.broadcast({"type": "rules", "data": updated})
        return updated

    @router.get("/api/alerts")
    async def get_alerts(limit: int = 50, only_unacked: bool = False) -> dict[str, Any]:
        return {_KEY_ITEMS: db.get_alerts(limit=limit, only_unacked=only_unacked)}

    @router.post("/api/alerts/{alert_id}/ack")
    async def ack_alert(alert_id: int, user: str = Depends(require_auth)) -> dict[str, Any]:
        if not db.acknowledge_alert(alert_id):
            raise HTTPException(status_code=404, detail="Alert not found or already acknowledged.")
        return {"acknowledged": True, "id": alert_id, "by": user}

    @router.get("/api/audit", dependencies=[Depends(require_auth)])
    async def get_audit(limit: int = 50) -> dict[str, Any]:
        return {_KEY_ITEMS: db.get_audit_log(limit=limit)}

    @router.post("/api/simulation/trigger", dependencies=[Depends(require_auth)])
    async def trigger_sim(body: SimulationEventRequest) -> dict[str, Any]:
        try:
            res = controller.trigger_simulation_event(body.event)
            state = await controller.step()
            await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
            return {"trigger": res, _KEY_STATE: state}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/diagnostics/serial-ports")
    async def list_serial_ports(settings: Settings = Depends(get_app_settings)) -> dict[str, Any]:
        return _describe_serial_ports_snapshot(settings)


def _register_device_and_history_routes(router: APIRouter, controller: Any, db: Any, ws_manager: Any) -> None:
    _register_core_device_routes(router, controller, ws_manager)
    _register_device_and_led_routes(router, controller, ws_manager)
    _register_oled_and_buzzer_routes(router, controller, ws_manager)
    _register_history_and_diag_routes(router, controller, db, ws_manager)


async def _run_ai_command_reply(
    body: VoiceCommandRequest,
    request: Request,
    settings: Settings,
    deps: _VoiceDeps,
    ctx: dict[str, Any],
    is_private: bool,
) -> tuple[str, str, str, float, float, dict[str, int] | None, bool, str, bool]:
    prefs = ctx["prefs"]
    state = ctx[_KEY_STATE]
    recent = [] if is_private else deps.db.get_voice_history(limit=6)
    mem_ctx = deps.memory_mgr.build_memory_summary()
    client_host = request.client.host if request.client else None
    raw_q = ctx["parsed"].cleaned_text or body.text

    if client_host != "testclient" and is_local_client(client_host):
        ai_plan = await TaskPlanner.plan_with_ai_if_actionable(raw_q, deps.assistant.ai_engine)
        if ai_plan.is_task and ai_plan.steps:
            step = ai_plan.steps[0]
            ver = await asyncio.to_thread(deps.assistant.task_executor.execute_step, step.tool, step.params, db=deps.db)
            return ver.summary, "task_planner", deps.assistant.ai_engine.get_provider_model("ollama"), 0.0, 0.0, None, False, "", False

    resolved_q = raw_q if is_private else deps.memory_mgr.resolve_followup_prompt(raw_q, recent)
    ai_mode, pref_prov, fallback, allow_paid = _effective_ai_config(prefs, settings)
    t_prov0 = time.perf_counter()
    ai_res = await deps.assistant.ask_general_ai_detailed(
        resolved_q,
        _build_room_summary(state),
        language=ctx["eff_lang"],
        ai_mode=ai_mode,
        preferred_provider=pref_prov,
        fallback_enabled=fallback,
        allow_paid_fallback=allow_paid,
        address_as=ctx["addr"],
        recent_turns=recent,
        memory_context=mem_ctx,
        detailed=ctx["detailed"],
    )
    provider_wait_ms = round((time.perf_counter() - t_prov0) * 1000.0, 1)
    return (
        ai_res.text,
        ai_res.provider,
        ai_res.model,
        ai_res.latency_ms,
        provider_wait_ms,
        ai_res.usage,
        ai_res.fallback_used,
        ai_res.fallback_reason,
        ai_res.is_paid,
    )


async def _stream_ai_or_plan_chunks(
    body: VoiceCommandRequest,
    request: Request,
    settings: Settings,
    deps: _VoiceDeps,
    ctx: dict[str, Any],
    is_private: bool,
) -> AsyncIterator[dict[str, Any]]:
    prefs = ctx["prefs"]
    state = ctx[_KEY_STATE]
    ai_mode, pref_prov, fallback, allow_paid = _effective_ai_config(prefs, settings)
    recent = [] if is_private else deps.db.get_voice_history(limit=6)
    mem_ctx = deps.memory_mgr.build_memory_summary()
    raw_q = ctx["parsed"].cleaned_text or body.text
    req_host = request.client.host if request.client else None

    if req_host != "testclient" and is_local_client(req_host):
        ai_plan = await TaskPlanner.plan_with_ai_if_actionable(raw_q, deps.assistant.ai_engine)
        if ai_plan.is_task and ai_plan.steps:
            step = ai_plan.steps[0]
            ver = await asyncio.to_thread(deps.assistant.task_executor.execute_step, step.tool, step.params, db=deps.db)
            yield {"type": "chunk", "text": ver.summary, _KEY_PROVIDER: "task_planner"}
            yield {
                "type": "result",
                _KEY_PROVIDER: "task_planner",
                _KEY_MODEL: deps.assistant.ai_engine.get_provider_model("ollama"),
                _KEY_LATENCY: 0.0,
                "provider_wait_ms": 0.0,
                _KEY_USAGE: None,
                _KEY_FALLBACK_USED: False,
                _KEY_FALLBACK_REASON: "",
                _KEY_IS_PAID: False,
            }
            return

    resolved_q = raw_q if is_private else deps.memory_mgr.resolve_followup_prompt(raw_q, recent)
    t_prov0 = time.perf_counter()
    async for ev in deps.assistant.stream_general_ai(
        resolved_q,
        _build_room_summary(state),
        language=ctx["eff_lang"],
        ai_mode=ai_mode,
        preferred_provider=pref_prov,
        fallback_enabled=fallback,
        allow_paid_fallback=allow_paid,
        address_as=ctx["addr"],
        recent_turns=recent,
        memory_context=mem_ctx,
        detailed=ctx["detailed"],
    ):
        if ev["type"] == "chunk":
            yield {"type": "chunk", "text": ev["text"], _KEY_PROVIDER: ev.get(_KEY_PROVIDER)}
        elif ev["type"] == "result":
            yield {**ev, "provider_wait_ms": round((time.perf_counter() - t_prov0) * 1000.0, 1)}


def _sync_voice_prefs_to_tts(
    body: PreferencesUpdateRequest,
    controller: Any,
    db: Any,
    assistant: NovaAssistant,
    user: str,
) -> dict[str, Any]:
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    prefs = db.update_preferences(updates)
    for key, attr, cast in (
        ("volume", "volume", float),
        ("tts_enabled", "enabled", bool),
        ("voice_gender", "voice_gender", str),
        ("speech_speed", "speech_speed", float),
    ):
        if key in prefs:
            setattr(assistant.tts, attr, cast(prefs[key]))
    db.log_device_action(user, "voice_preferences", "update", controller.mode, True, str(updates))
    return prefs


async def _exec_synthesize_tts(body: SpeakRequest, db: Any, assistant: NovaAssistant) -> Response:
    prefs = db.get_preferences()
    if not prefs.get("tts_enabled", True):
        raise HTTPException(status_code=400, detail="TTS is disabled.")
    lang_code = body.language.split("-")[0].lower()
    gender = body.gender or str(prefs.get("voice_gender", "male"))
    speed = body.speed if body.speed is not None else float(prefs.get("speech_speed", 1.0))

    if prefs.get("online_tts_opt_in", True):
        try:
            mp3 = await asyncio.wait_for(
                assistant.tts.synthesize_neural_mp3(body.text, language=lang_code, gender=gender, speed=speed),
                timeout=4.0,
            )
            if mp3:
                return Response(content=mp3, media_type="audio/mpeg", headers={"X-TTS-Provider": "edge-neural-online"})
        except Exception as exc:
            timing_log.debug("Edge TTS unavailable, falling back to local Piper: %s", exc)

    try:
        wav = await asyncio.to_thread(assistant.tts.synthesize_piper_wav, body.text, gender, speed)
        return Response(content=wav, media_type="audio/wav", headers={"X-TTS-Provider": "piper-offline"})
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"TTS synthesis unavailable: {exc}") from exc


def _build_ai_public_status(request: Request, settings: Settings, db: Any, assistant: NovaAssistant) -> dict[str, Any]:
    auth_ok = not settings.auth_enabled
    if not auth_ok:
        auth_hdr = request.headers.get("authorization", "")
        tok = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else request.cookies.get(_KEY_AUTH_TOKEN_COOKIE)
        auth_ok = bool(tok and verify_access_token(tok, settings.secret_key))

    prefs = db.get_preferences()
    ai_mode, pref_prov, fallback, allow_paid = _effective_ai_config(prefs, settings)
    ollama_probe = assistant.ai_engine.get_cached_ollama_status()
    net_probe = assistant.ai_engine.get_internet_status()
    return {
        "authenticated": auth_ok,
        "is_localhost": is_local_client(request.client.host if request.client else None),
        "internet_reachable": bool(net_probe.get("reachable")),
        "internet_detail": net_probe.get("detail", ""),
        "ai_mode": ai_mode,
        "preferred_provider": pref_prov,
        "ai_fallback_enabled": fallback,
        "ai_allow_paid_fallback": allow_paid,
        "offline_ollama_ready": bool(ollama_probe.get("ready")),
        "installed_ollama_models": ollama_probe.get("installed") or [],
        "local_default_model": assistant.ai_engine.get_provider_model("ollama"),
        "providers": assistant.ai_engine.get_providers_snapshot(include_masked_keys=False),
    }


def _apply_ai_settings_update(
    body: AISettingsUpdateRequest,
    settings: Settings,
    controller: Any,
    db: Any,
    user: str,
) -> None:
    env_updates: dict[str, str] = {}
    pref_updates: dict[str, Any] = {}
    if body.ai_mode is not None:
        norm = normalize_ai_mode(body.ai_mode)
        env_updates["AI_MODE"] = norm
        pref_updates["ai_mode"] = norm
    if body.preferred_provider is not None:
        env_updates["AI_PREFERRED_PROVIDER"] = body.preferred_provider
        env_updates["AI_PROVIDER"] = body.preferred_provider
        pref_updates["preferred_provider"] = body.preferred_provider
    if body.ai_fallback_enabled is not None:
        env_updates["AI_FALLBACK_ENABLED"] = "true" if body.ai_fallback_enabled else "false"
        pref_updates["ai_fallback_enabled"] = body.ai_fallback_enabled
    if body.ai_allow_paid_fallback is not None:
        env_updates["AI_ALLOW_PAID_FALLBACK"] = "true" if body.ai_allow_paid_fallback else "false"
        pref_updates["ai_allow_paid_fallback"] = body.ai_allow_paid_fallback
    if env_updates:
        apply_ai_updates_to_settings(settings, env_updates)
    if pref_updates:
        db.update_preferences(pref_updates)
    db.log_device_action(user, "ai_settings", "update", controller.mode, True, str(pref_updates))


def _update_provider_key_helper(
    provider: str,
    body: AIKeyUpdateRequest,
    settings: Settings,
    controller: Any,
    db: Any,
    assistant: NovaAssistant,
    user: str,
) -> dict[str, Any]:
    pid = provider.strip().lower()
    if pid not in ALL_PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Unsupported AI provider: {provider}")
    meta = PROVIDER_METADATA[pid]
    env_updates: dict[str, str] = {}
    if body.api_key is not None:
        if not meta.get("key_env"):
            raise HTTPException(status_code=400, detail=f"Provider '{pid}' does not use an API key.")
        clean_key = body.api_key.strip()
        env_updates[meta["key_env"]] = clean_key
        tel = assistant.ai_engine._telemetry[pid]
        tel.connection_status = "untested" if clean_key else "not_configured"
        tel.rate_limit_warning = ""
        tel.last_error = ""
    if body.model is not None and body.model.strip():
        env_updates[meta["model_env"]] = body.model.strip()
    if not env_updates:
        raise HTTPException(status_code=400, detail="Provide api_key and/or model to update.")
    try:
        apply_ai_updates_to_settings(settings, env_updates)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.log_device_action(user, f"{_AI_PROV_PREFIX}{pid}", "update_config", controller.mode, True, ",".join(env_updates.keys()))
    cards = assistant.ai_engine.get_providers_snapshot(include_masked_keys=True)
    return {"updated": True, _KEY_PROVIDER: next(c for c in cards if c["id"] == pid)}


async def _exec_voice_command_endpoint(
    body: VoiceCommandRequest,
    request: Request,
    settings: Settings,
    deps: _VoiceDeps,
    user: str,
) -> dict[str, Any]:
    t_req0 = time.perf_counter()
    ctx = await _run_deterministic_command(body, request, settings, deps, user)
    t_intent_ms = round((time.perf_counter() - t_req0) * 1000.0, 1)
    parsed = ctx["parsed"]
    prefs = ctx["prefs"]
    eff_lang = ctx["eff_lang"]
    state = ctx[_KEY_STATE]
    reply = ctx[_KEY_REPLY]
    is_private = body.private_chat if body.private_chat is not None else bool(prefs.get(_KEY_PRIVATE_CHAT, False))

    provider_used, model_used, latency_ms, provider_wait_ms, usage, fallback_used, fallback_reason, is_paid = (
        "deterministic_local", "allowlist", 0.0, 0.0, None, False, "", False
    )
    if reply is None:
        reply, provider_used, model_used, latency_ms, provider_wait_ms, usage, fallback_used, fallback_reason, is_paid = (
            await _run_ai_command_reply(body, request, settings, deps, ctx, is_private)
        )

    if not is_private:
        deps.db.add_voice_history(
            source=body.source, language=eff_lang, transcript=body.text,
            intent=parsed.intent, reply=reply, action_taken=ctx[_KEY_ACTION_TAKEN],
        )
    await deps.ws_manager.broadcast({"type": _KEY_STATE, "data": state})
    total_ms = round((time.perf_counter() - t_req0) * 1000.0, 1)
    timing_log.info("voice_command intent=%s provider=%s intent_ms=%.1f provider_wait_ms=%.1f total_ms=%.1f", parsed.intent, provider_used, t_intent_ms, provider_wait_ms, total_ms)
    followup_s = 0 if parsed.intent == _INTENT_STOP_SPEAKING else int(prefs.get(_KEY_FOLLOWUP, 15))
    return {
        _KEY_INTENT: parsed.intent, _KEY_LANGUAGE: eff_lang, "wake_word_detected": parsed.wake_word_detected,
        _KEY_REPLY: reply, _KEY_ACTION_TAKEN: ctx[_KEY_ACTION_TAKEN], _KEY_UI_ACTION: ctx[_KEY_UI_ACTION],
        _KEY_PENDING_CONF: ctx[_KEY_PENDING_CONF], _KEY_FOLLOWUP: followup_s, _KEY_SESSION: deps.session_mgr.snapshot(),
        _KEY_PRIVATE_CHAT: is_private, _KEY_PROVIDER: provider_used, _KEY_MODEL: model_used, _KEY_LATENCY: latency_ms,
        "timings_ms": {"intent_ms": t_intent_ms, "provider_wait_ms": provider_wait_ms, "total_ms": total_ms},
        _KEY_USAGE: usage, _KEY_FALLBACK_USED: fallback_used, _KEY_FALLBACK_REASON: fallback_reason,
        _KEY_IS_PAID: is_paid, _KEY_TASK_PROG: ctx.get(_KEY_TASK_PROG), _KEY_STATE: state,
        "preferences": deps.db.get_preferences(),
    }


async def _voice_sse_generator(
    body: VoiceCommandRequest,
    request: Request,
    settings: Settings,
    deps: _VoiceDeps,
    user: str,
) -> AsyncIterator[str]:
    t_req0 = time.perf_counter()
    ctx = await _run_deterministic_command(body, request, settings, deps, user)
    t_intent_ms = round((time.perf_counter() - t_req0) * 1000.0, 1)
    parsed, prefs, eff_lang, state = ctx["parsed"], ctx["prefs"], ctx["eff_lang"], ctx[_KEY_STATE]
    is_private = body.private_chat if body.private_chat is not None else bool(prefs.get(_KEY_PRIVATE_CHAT, False))
    followup_s = 0 if parsed.intent == _INTENT_STOP_SPEAKING else int(prefs.get(_KEY_FOLLOWUP, 15))

    meta_payload = {
        "type": "meta", _KEY_INTENT: parsed.intent, _KEY_LANGUAGE: eff_lang,
        "wake_word_detected": parsed.wake_word_detected, _KEY_ACTION_TAKEN: ctx[_KEY_ACTION_TAKEN],
        _KEY_UI_ACTION: ctx[_KEY_UI_ACTION], _KEY_PENDING_CONF: ctx[_KEY_PENDING_CONF],
        _KEY_TASK_PROG: ctx.get(_KEY_TASK_PROG), _KEY_FOLLOWUP: followup_s,
        "intent_ms": t_intent_ms, _KEY_PRIVATE_CHAT: is_private, _KEY_STATE: state,
    }
    yield f"{_SSE_DATA_PREFIX}{json.dumps(meta_payload)}\n\n"

    full_parts: list[str] = []
    provider_used, model_used, latency_ms, provider_wait_ms, usage, fallback_used, fallback_reason, is_paid = (
        "deterministic_local", "allowlist", 0.0, 0.0, None, False, "", False
    )
    if ctx[_KEY_REPLY] is not None:
        full_parts.append(ctx[_KEY_REPLY])
        yield f"{_SSE_DATA_PREFIX}{json.dumps({'type': 'chunk', 'text': ctx[_KEY_REPLY], _KEY_PROVIDER: provider_used})}\n\n"
    else:
        async for ev in _stream_ai_or_plan_chunks(body, request, settings, deps, ctx, is_private):
            if ev["type"] == "chunk":
                full_parts.append(ev["text"])
                yield f"{_SSE_DATA_PREFIX}{json.dumps(ev)}\n\n"
            elif ev["type"] == "result":
                provider_wait_ms = ev["provider_wait_ms"]
                provider_used, model_used, latency_ms = ev[_KEY_PROVIDER], ev[_KEY_MODEL], ev[_KEY_LATENCY]
                usage, fallback_used, fallback_reason, is_paid = ev[_KEY_USAGE], ev[_KEY_FALLBACK_USED], ev[_KEY_FALLBACK_REASON], ev[_KEY_IS_PAID]

    full_reply = "".join(full_parts).strip()
    if not is_private and full_reply:
        deps.db.add_voice_history(
            source=body.source, language=eff_lang, transcript=body.text,
            intent=parsed.intent, reply=full_reply, action_taken=ctx[_KEY_ACTION_TAKEN],
        )
    await deps.ws_manager.broadcast({"type": _KEY_STATE, "data": state})
    total_ms = round((time.perf_counter() - t_req0) * 1000.0, 1)
    timing_log.info("voice_stream intent=%s provider=%s intent_ms=%.1f provider_wait_ms=%.1f total_ms=%.1f", parsed.intent, provider_used, t_intent_ms, provider_wait_ms, total_ms)
    done_payload = {
        "type": "done", _KEY_INTENT: parsed.intent, _KEY_LANGUAGE: eff_lang, _KEY_REPLY: full_reply,
        _KEY_ACTION_TAKEN: ctx[_KEY_ACTION_TAKEN], _KEY_UI_ACTION: ctx[_KEY_UI_ACTION],
        _KEY_PENDING_CONF: ctx[_KEY_PENDING_CONF], _KEY_TASK_PROG: ctx.get(_KEY_TASK_PROG),
        _KEY_FOLLOWUP: followup_s, _KEY_SESSION: deps.session_mgr.snapshot(), _KEY_PRIVATE_CHAT: is_private,
        _KEY_PROVIDER: provider_used, _KEY_MODEL: model_used, _KEY_LATENCY: latency_ms,
        "timings_ms": {"intent_ms": t_intent_ms, "provider_wait_ms": provider_wait_ms, "total_ms": total_ms},
        _KEY_USAGE: usage, _KEY_FALLBACK_USED: fallback_used, _KEY_FALLBACK_REASON: fallback_reason,
        _KEY_IS_PAID: is_paid, _KEY_STATE: state,
    }
    yield f"{_SSE_DATA_PREFIX}{json.dumps(done_payload)}\n\n"


def _register_voice_history_and_mem_routes(router: APIRouter, controller: Any, db: Any, assistant: NovaAssistant) -> None:
    @router.get("/api/voice/history")
    async def voice_history(limit: int = 30) -> dict[str, Any]:
        return {_KEY_ITEMS: db.get_voice_history(limit=limit)}

    @router.delete("/api/voice/history")
    async def clear_voice_history(user: str = Depends(require_auth)) -> dict[str, Any]:
        deleted = db.clear_voice_history()
        db.log_device_action(user, "voice_history", "clear", controller.mode, True, f"Deleted {deleted} messages")
        return {"cleared": True, "deleted": deleted}

    @router.get("/api/voice/preferences")
    async def get_voice_preferences() -> dict[str, Any]:
        return db.get_preferences()

    @router.put("/api/voice/preferences")
    async def update_voice_preferences(body: PreferencesUpdateRequest, user: str = Depends(require_auth)) -> dict[str, Any]:
        return _sync_voice_prefs_to_tts(body, controller, db, assistant, user)

    @router.get("/api/memory")
    async def list_memories() -> dict[str, Any]:
        return {_KEY_ITEMS: db.list_memories()}

    @router.put("/api/memory")
    async def upsert_memory(body: MemoryUpsertRequest, user: str = Depends(require_auth)) -> dict[str, Any]:
        try:
            item = db.upsert_memory(body.mem_key, body.category, body.mem_value)
            db.log_device_action(user, "personal_memory", "upsert", controller.mode, True, item["mem_key"])
            return item
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.delete("/api/memory/{memory_id}", dependencies=[Depends(require_auth)])
    async def delete_memory(memory_id: int) -> dict[str, Any]:
        if not db.delete_memory(memory_id):
            raise HTTPException(status_code=404, detail="Memory item not found.")
        return {"deleted": True, "id": memory_id}


def _register_voice_audio_and_laptop_routes(router: APIRouter, controller: Any, db: Any, assistant: NovaAssistant, laptop_ctrl: JarvisLaptopTools) -> None:
    @router.get("/api/voice/capabilities")
    async def voice_capabilities() -> dict[str, Any]:
        caps = assistant.capabilities()
        try:
            caps["audio_inputs"] = VoiceListener.list_input_devices()
        except Exception:
            caps["audio_inputs"] = []
        caps["preferences"] = db.get_preferences()
        return caps

    @router.post("/api/voice/transcribe", dependencies=[Depends(require_auth)])
    async def transcribe_voice_upload(
        audio: UploadFile = File(...),
        language: str = Form("en"),
    ) -> dict[str, Any]:
        prefs = db.get_preferences()
        if prefs.get("mic_muted"):
            raise HTTPException(status_code=400, detail="Microphone is muted in preferences.")
        wav_bytes = await audio.read()
        return assistant.stt.transcribe_wav_bytes(wav_bytes, language=language.split("-")[0].lower())

    @router.post("/api/voice/tts", dependencies=[Depends(require_auth)])
    async def synthesize_voice_tts(body: SpeakRequest) -> Response:
        return await _exec_synthesize_tts(body, db, assistant)

    @router.post("/api/voice/preview", dependencies=[Depends(require_auth)])
    async def preview_voice(body: SpeakRequest) -> dict[str, Any]:
        prefs = db.get_preferences()
        lang_code = body.language.split("-")[0].lower()
        gender = body.gender or str(prefs.get("voice_gender", "male"))
        speed = body.speed if body.speed is not None else float(prefs.get("speech_speed", 1.0))
        return {"preview": assistant.tts.speak(body.text, language=lang_code, gender=gender, speed=speed), "requires_internet": False}

    @router.post("/api/voice/stop", dependencies=[Depends(require_auth)])
    async def stop_voice_speaking() -> dict[str, Any]:
        assistant.tts.stop()
        return {"stopped": True}

    @router.post("/api/laptop/execute")
    async def execute_laptop_action(
        body: LaptopActionRequest,
        request: Request,
        user: str = Depends(require_auth),
    ) -> dict[str, Any]:
        client_host = request.client.host if request.client else None
        if not is_local_client(client_host):
            raise HTTPException(status_code=403, detail=_LOCAL_RESTRICTED_DETAIL)
        prefs = db.get_preferences()
        mems = {m["mem_key"]: m["mem_value"] for m in db.list_memories()}
        try:
            res = laptop_ctrl.execute(
                body.intent, argument=body.argument, confirmed=body.confirmed,
                require_confirmation=bool(prefs.get("require_laptop_confirm", True)),
                favorite_music=mems.get("favorite_music", _DEFAULT_MUSIC),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        db.log_device_action(user, "laptop_automation", body.intent, controller.mode, bool(res.get("executed")), res.get("message", ""))
        return res


def _register_ai_settings_routes(router: APIRouter, controller: Any, db: Any, assistant: NovaAssistant) -> None:
    @router.get("/api/ai/status")
    async def get_ai_public_status(request: Request, settings: Settings = Depends(get_app_settings)) -> dict[str, Any]:
        return _build_ai_public_status(request, settings, db, assistant)

    @router.get("/api/ai/settings", dependencies=[Depends(require_auth)])
    async def get_ai_settings_localhost(
        request: Request,
        settings: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        _require_localhost_only(request)
        prefs = db.get_preferences()
        ai_mode, pref_prov, fallback, allow_paid = _effective_ai_config(prefs, settings)
        await assistant.ai_engine.probe_ollama(allow_lazy_start=False)
        return {
            "localhost_only": True, "ai_mode": ai_mode, "preferred_provider": pref_prov,
            "ai_fallback_enabled": fallback, "ai_allow_paid_fallback": allow_paid,
            "providers": assistant.ai_engine.get_providers_snapshot(include_masked_keys=True),
        }

    @router.put("/api/ai/settings")
    async def update_ai_settings_localhost(
        body: AISettingsUpdateRequest,
        request: Request,
        settings: Settings = Depends(get_app_settings),
        user: str = Depends(require_auth),
    ) -> dict[str, Any]:
        _require_localhost_only(request)
        _apply_ai_settings_update(body, settings, controller, db, user)
        return await get_ai_settings_localhost(request, settings)

    @router.put("/api/ai/keys/{provider}")
    async def update_provider_key_localhost(
        provider: str,
        body: AIKeyUpdateRequest,
        request: Request,
        settings: Settings = Depends(get_app_settings),
        user: str = Depends(require_auth),
    ) -> dict[str, Any]:
        _require_localhost_only(request)
        return _update_provider_key_helper(provider, body, settings, controller, db, assistant, user)

    @router.delete("/api/ai/keys/{provider}")
    async def delete_provider_key_localhost(
        provider: str,
        request: Request,
        settings: Settings = Depends(get_app_settings),
        user: str = Depends(require_auth),
    ) -> dict[str, Any]:
        _require_localhost_only(request)
        pid = provider.strip().lower()
        if pid not in ALL_PROVIDERS or not PROVIDER_METADATA[pid].get("key_env"):
            raise HTTPException(status_code=400, detail=f"No removable API key for provider '{provider}'.")
        key_env = PROVIDER_METADATA[pid]["key_env"]
        apply_ai_updates_to_settings(settings, {key_env: ""})
        tel = assistant.ai_engine._telemetry[pid]
        tel.connection_status = "not_configured"
        tel.rate_limit_warning = ""
        tel.last_error = ""
        db.log_device_action(user, f"{_AI_PROV_PREFIX}{pid}", "delete_key", controller.mode, True, key_env)
        cards = assistant.ai_engine.get_providers_snapshot(include_masked_keys=True)
        return {"deleted": True, _KEY_PROVIDER: next(c for c in cards if c["id"] == pid)}

    @router.post("/api/ai/test/{provider}")
    async def test_provider_connection_localhost(
        provider: str,
        request: Request,
        user: str = Depends(require_auth),
    ) -> dict[str, Any]:
        _require_localhost_only(request)
        try:
            res = await assistant.ai_engine.test_connection(provider)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        cards = assistant.ai_engine.get_providers_snapshot(include_masked_keys=True)
        card = next(c for c in cards if c["id"] == provider.strip().lower())
        db.log_device_action(user, f"{_AI_PROV_PREFIX}{provider}", "test_connection", controller.mode, bool(res["ok"]), str(res["status"]))
        return {"test": res, _KEY_PROVIDER: card}


def _register_voice_and_ai_routes(router: APIRouter, deps: _VoiceDeps) -> None:
    _register_voice_history_and_mem_routes(router, deps.controller, deps.db, deps.assistant)
    _register_voice_audio_and_laptop_routes(router, deps.controller, deps.db, deps.assistant, deps.laptop_ctrl)
    _register_ai_settings_routes(router, deps.controller, deps.db, deps.assistant)

    @router.post("/api/voice/command")
    async def process_voice_command(
        body: VoiceCommandRequest,
        request: Request,
        settings: Settings = Depends(get_app_settings),
        user: str = Depends(require_auth),
    ) -> dict[str, Any]:
        return await _exec_voice_command_endpoint(body, request, settings, deps, user)

    @router.post("/api/voice/stream")
    async def stream_voice_command(
        body: VoiceCommandRequest,
        request: Request,
        settings: Settings = Depends(get_app_settings),
        user: str = Depends(require_auth),
    ) -> StreamingResponse:
        return StreamingResponse(
            _voice_sse_generator(body, request, settings, deps, user),
            media_type="text/event-stream",
        )


def _apply_telegram_env_updates(body: TelegramConfigRequest, settings: Settings, controller: Any) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if body.bot_token is not None:
        updates["TELEGRAM_BOT_TOKEN"] = body.bot_token.strip()
    if body.chat_id is not None:
        updates["TELEGRAM_CHAT_ID"] = body.chat_id.strip()
    if body.enabled is not None:
        updates["TELEGRAM_ENABLED"] = "true" if body.enabled else "false"
    if body.emergency_alerts_enabled is not None:
        updates["EMERGENCY_ALERTS_ENABLED"] = "true" if body.emergency_alerts_enabled else "false"
    if body.report_interval_seconds is not None:
        updates["REPORT_INTERVAL_SECONDS"] = str(int(body.report_interval_seconds))
    apply_ai_updates_to_settings(settings, updates)
    controller.notifier.settings = settings
    return controller.notifier.status_snapshot()


def _register_telegram_routes(router: APIRouter, controller: Any, db: Any, ws_manager: Any) -> None:
    @router.websocket("/ws/live")
    async def ws_live(websocket: WebSocket) -> None:
        await ws_manager.connect(websocket)
        try:
            await websocket.send_json({"type": _KEY_STATE, "data": controller.get_public_state()})
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            ws_manager.disconnect(websocket)

    @router.get("/api/telegram/status", dependencies=[Depends(require_auth)])
    async def telegram_status() -> dict[str, Any]:
        return controller.notifier.status_snapshot()

    @router.get("/api/telegram/logs", dependencies=[Depends(require_auth)])
    async def telegram_logs(limit: int = 30) -> dict[str, Any]:
        return {_KEY_ITEMS: db.get_notification_logs(limit=limit)}

    @router.put("/api/telegram/config", dependencies=[Depends(require_auth)])
    async def update_telegram_config(
        body: TelegramConfigRequest,
        request: Request,
        settings: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        _require_localhost_only(request)
        return _apply_telegram_env_updates(body, settings, controller)

    @router.post("/api/telegram/discover-chat", dependencies=[Depends(require_auth)])
    async def telegram_discover_chat(request: Request) -> dict[str, Any]:
        _require_localhost_only(request)
        try:
            chats = controller.notifier.fetch_recent_chats_for_setup()
            return {"ok": True, "chats": chats}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/telegram/test", dependencies=[Depends(require_auth)])
    async def telegram_test() -> dict[str, Any]:
        return controller.notifier.send_message_sync(
            "JARVIS AI — SmartRoom Telegram test notification succeeded.",
            category="test", severity="info", queue_on_failure=False,
        )

    @router.post("/api/telegram/report-now", dependencies=[Depends(require_auth)])
    async def telegram_report_now() -> dict[str, Any]:
        return controller.run_scheduled_report_tick(force=True)

    @router.post("/api/telegram/pause", dependencies=[Depends(require_auth)])
    async def telegram_pause_routine() -> dict[str, Any]:
        controller.notifier.set_routine_paused(True)
        state = controller.get_public_state()
        await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
        return {"routine_paused": True, "emergency_alerts_enabled": controller.settings.emergency_alerts_enabled}

    @router.post("/api/telegram/resume", dependencies=[Depends(require_auth)])
    async def telegram_resume_routine() -> dict[str, Any]:
        controller.notifier.set_routine_paused(False)
        state = controller.get_public_state()
        await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
        return {"routine_paused": False, "emergency_alerts_enabled": controller.settings.emergency_alerts_enabled}


def _register_location_routes(
    router: APIRouter,
    controller: Any,
    db: Any,
    ws_manager: Any,
    multi_loc: MultiLocationManager,
) -> None:
    @router.post("/api/emergency/ack")
    async def acknowledge_emergency_route(user: str = Depends(require_auth)) -> dict[str, Any]:
        state = controller.acknowledge_emergency(actor=user)
        await ws_manager.broadcast({"type": _KEY_STATE, "data": state})
        return state

    @router.get("/api/locations", dependencies=[Depends(require_auth)])
    async def list_locations() -> dict[str, Any]:
        return {_KEY_ITEMS: db.list_locations()}

    @router.get("/api/locations/{node_id}/history", dependencies=[Depends(require_auth)])
    async def get_location_history(node_id: str, limit: int = 100) -> dict[str, Any]:
        return {"node_id": node_id, "summary": multi_loc.node_summary(node_id), _KEY_ITEMS: db.get_history(limit=limit, location_id=node_id)}

    @router.post("/api/locations/{node_id}/ingest", dependencies=[Depends(require_auth)])
    async def ingest_location_node(node_id: str, body: dict[str, Any]) -> dict[str, Any]:
        res = multi_loc.ingest_node_telemetry(
            node_id=node_id,
            label=str(body.get("label") or node_id),
            room_name=str(body.get("room_name") or node_id),
            raw_payload=body.get("payload") or body,
            transport=str(body.get("transport") or "mqtt"),
            node_type=str(body.get("node_type") or _MODE_SIM),
            online=bool(body.get("online", True)),
        )
        await ws_manager.broadcast({"type": _KEY_STATE, "data": controller.get_public_state()})
        return res

    @router.post("/api/locations/demo-sim", dependencies=[Depends(require_auth)])
    async def seed_demo_locations() -> dict[str, Any]:
        nodes = multi_loc.create_demo_simulated_nodes()
        await ws_manager.broadcast({"type": _KEY_STATE, "data": controller.get_public_state()})
        return {"seeded": len(nodes), "nodes": nodes, "is_simulated": True}


def build_router(controller: Any, db: Any, ws_manager: Any) -> APIRouter:
    router = APIRouter()
    assistant = NovaAssistant(controller.settings)
    controller.assistant = assistant
    if not hasattr(controller, "session_manager") or controller.session_manager is None:
        controller.session_manager = JarvisSessionManager(duration_seconds=float(controller.settings.jarvis_session_seconds))
    session_mgr: JarvisSessionManager = controller.session_manager
    laptop_ctrl = JarvisLaptopTools()
    memory_mgr = ConversationMemoryManager(db)
    memory_mgr.ensure_defaults()
    multi_loc = MultiLocationManager(controller.settings, db)
    deps = _VoiceDeps(
        controller=controller, db=db, ws_manager=ws_manager,
        assistant=assistant, session_mgr=session_mgr,
        laptop_ctrl=laptop_ctrl, memory_mgr=memory_mgr,
    )

    _register_auth_and_session_routes(router, controller, ws_manager, session_mgr)
    _register_device_and_history_routes(router, controller, db, ws_manager)
    _register_voice_and_ai_routes(router, deps)
    _register_telegram_routes(router, controller, db, ws_manager)
    _register_location_routes(router, controller, db, ws_manager, multi_loc)
    return router
