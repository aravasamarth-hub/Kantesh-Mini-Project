"""Hassil + Priority 1-5 Local Intent Engine for JARVIS AI with negation safety.

Priority Levels:
  1 -> Emergency & alarm acknowledgement / stop-speaking / standby
  2 -> Deterministic Room Hardware commands (Fan, Light, Buzzer, LEDs, OLED)
  3 -> Sensor readings, diagnostics & environmental/Telegram reports
  4 -> Personal Assistant, Laptop telemetry/apps, timers, reminders & memory
  5 -> General AI fallback (Local Ollama / Free Cloud API)
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from hassil import Intents, recognize

_NEGATION_ACTUATOR_RE = re.compile(
    r"\b(?:do\s+not|don't|dont|never|please\s+don't|avoid|mat\s+karo|band\s+mat|beda)\b",
    flags=re.IGNORECASE,
)

# Strictly offline Hassil intent definitions for deterministic SmartRoom phrases
_HASSIL_GRAMMAR: dict[str, Any] = {
    "language": "en",
    "intents": {
        "emergency_ack": {
            "data": [
                {
                    "sentences": [
                        "(acknowledge|clear|confirm|dismiss) [the] (emergency|alert|alarm)",
                        "emergency acknowledged",
                        "i checked [the] room",
                    ]
                }
            ]
        },
        "send_report_phone": {
            "data": [
                {
                    "sentences": [
                        "send [a|the|current|latest] [room|sensor] (report|status|summary) to [my] (phone|telegram|mobile)",
                        "telegram [room] (report|status)",
                        "notify [my] phone",
                    ]
                }
            ]
        },
        "query_esp32_status": {
            "data": [
                {
                    "sentences": [
                        "(is|check) [the] esp32 [connected|online|working|status]",
                        "check sensor controller",
                    ]
                }
            ]
        },
        "query_arduino_status": {
            "data": [
                {
                    "sentences": [
                        "(is|check) [the] (arduino|uno|relay controller) [connected|online|working|status]",
                    ]
                }
            ]
        },
        "query_mq2": {
            "data": [
                {
                    "sentences": [
                        "(check|what is|read|show) [the] (mq2|mq-2|smoke|lpg|methane|combustible gas) [level|reading|sensor|status]",
                    ]
                }
            ]
        },
        "query_mq135": {
            "data": [
                {
                    "sentences": [
                        "(check|what is|read|show) [the] (mq135|mq-135) [level|reading|sensor|status]",
                    ]
                }
            ]
        },
        "query_last_motion": {
            "data": [
                {
                    "sentences": [
                        "(when was|last) motion [detected|seen|time]",
                        "last time someone was in [the] room",
                    ]
                }
            ]
        },
        "oled_off": {
            "data": [{"sentences": ["(turn|switch) off [the] oled [display|screen]", "oled off", "sleep display"]}]
        },
        "oled_on": {
            "data": [{"sentences": ["(turn|switch) on [the] oled [display|screen]", "oled on", "wake display"]}]
        },
        "oled_next": {
            "data": [{"sentences": ["(next|change|switch) oled (page|screen)", "show next [oled] page"]}]
        },
        "oled_page_0": {
            "data": [{"sentences": ["show (environment|temperature|home) on oled", "oled page (1|one|home)"]}]
        },
        "oled_page_1": {
            "data": [{"sentences": ["show (motion|lighting) on oled", "oled page (2|two|motion)"]}]
        },
        "oled_page_2": {
            "data": [{"sentences": ["show (gas|air|mq135|mq2) on oled", "oled page (3|three|air)"]}]
        },
        "oled_page_3": {
            "data": [{"sentences": ["show fan [status|state] on oled", "oled page (4|four|fan)"]}]
        },
        "oled_page_4": {
            "data": [{"sentences": ["show (system|jarvis) [status] on oled", "oled page (5|five|system)"]}]
        },
        "oled_auto": {
            "data": [{"sentences": ["auto (cycle|rotate) oled", "resume oled auto [pages|cycle]"]}]
        },
        "laptop_battery": {
            "data": [{"sentences": ["(what is|check|tell me) [my|the] [laptop] battery [level|percentage|status]"]}]
        },
        "laptop_cpu": {
            "data": [{"sentences": ["(what is|check|tell me) [my|the] cpu [usage|load|status]"]}]
        },
        "laptop_ram": {
            "data": [{"sentences": ["(what is|check|tell me) [my|the] (ram|memory) [usage|status|available]"]}]
        },
        "laptop_internet": {
            "data": [
                {"sentences": ["(check|do i have|is there|test) [an] internet [connection|working|online]"]}
            ]
        },
        "laptop_open_explorer": {
            "data": [{"sentences": ["(open|launch) [file] explorer", "open files"]}]
        },
        "laptop_open_arduino": {
            "data": [{"sentences": ["(open|launch) arduino [ide]"]}]
        },
        "laptop_read_report": {
            "data": [{"sentences": ["read [the] (latest|last|current) [room|sensor] report"]}]
        },
        "show_alerts": {
            "data": [{"sentences": ["(show|check|any|list) [active] alerts"]}]
        },
        "memory_recall": {
            "data": [
                {
                    "sentences": [
                        "what do you remember [about me]",
                        "show [my] memories",
                        "list what you remember",
                    ]
                }
            ]
        },
        "memory_clear": {
            "data": [
                {
                    "sentences": [
                        "clear [my|the] conversation history",
                        "clear chat history",
                    ]
                }
            ]
        },
    },
}

_COMPILED_INTENTS: Intents | None = None


def get_compiled_hassil_intents() -> Intents:
    global _COMPILED_INTENTS
    if _COMPILED_INTENTS is None:
        _COMPILED_INTENTS = Intents.from_dict(_HASSIL_GRAMMAR)
    return _COMPILED_INTENTS


def recognize_with_hassil(cleaned_text: str) -> str | None:
    """Attempt fast exact/slot matching with OHF-Voice hassil."""
    if not cleaned_text:
        return None
    try:
        res = recognize(cleaned_text.strip().lower(), get_compiled_hassil_intents())
        if res is not None and res.intent is not None:
            return str(res.intent.name)
    except Exception:
        pass
    return None


def has_negation_guard(cleaned_text: str) -> bool:
    """Detect negation phrases so 'Do not turn on the fan' never triggers actuators."""
    return bool(_NEGATION_ACTUATOR_RE.search(cleaned_text or ""))


@dataclass(frozen=True)
class IntentPriority:
    PRIORITY_EMERGENCY = 1
    PRIORITY_HARDWARE = 2
    PRIORITY_SENSOR_REPORT = 3
    PRIORITY_PERSONAL_LAPTOP = 4
    PRIORITY_GENERAL_AI = 5


def priority_of_intent(intent: str) -> int:
    if intent in ("emergency_ack", "buzzer_silence", "buzzer_off", "stop_speaking", "session_sleep"):
        return IntentPriority.PRIORITY_EMERGENCY
    if intent in (
        "fan_on", "fan_off", "fan_auto_enable", "fan_auto_disable",
        "light_on", "light_off", "both_on", "both_off", "all_off",
        "auto_enable", "auto_disable", "buzzer_on", "buzzer_test", "buzzer_beep1", "buzzer_beep4", "buzzer_auto",
        "led_green", "led_yellow", "led_red", "test_led_green", "test_led_yellow", "test_led_red",
        "led_green_on", "led_green_off", "led_green_auto", "led_green_blink", "led_green_test",
        "led_yellow_on", "led_yellow_off", "led_yellow_auto", "led_yellow_blink", "led_yellow_test",
        "led_red_on", "led_red_off", "led_red_auto", "led_red_blink", "led_red_test",
        "led_all_on", "led_all_off", "led_all_auto", "led_all_sequence",
        "oled_on", "oled_off", "oled_prev", "oled_next", "oled_auto", "oled_page_0", "oled_page_1", "oled_page_2", "oled_page_3", "oled_page_4",
    ):
        return IntentPriority.PRIORITY_HARDWARE
    if intent.startswith("query_") or intent in ("send_report_phone", "show_alerts", "show_history", "export_report"):
        return IntentPriority.PRIORITY_SENSOR_REPORT
    if intent == "general_chat":
        return IntentPriority.PRIORITY_GENERAL_AI
    return IntentPriority.PRIORITY_PERSONAL_LAPTOP
