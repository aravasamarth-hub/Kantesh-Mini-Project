"""Multilingual allowlisted natural-language command parser for JARVIS AI (SmartRoom + Laptop)."""

import re
from dataclasses import dataclass
from typing import Literal

from voice_assistant.intent_engine import (
    has_negation_guard,
    priority_of_intent,
    recognize_with_hassil,
)

IntentType = Literal[
    "wake_activate",
    "session_extend",
    "session_sleep",
    "emergency_ack",
    "negated_blocked",
    "fan_on",
    "fan_off",
    "fan_auto_enable",
    "fan_auto_disable",
    "buzzer_on",
    "buzzer_off",
    "buzzer_silence",
    "buzzer_test",
    "buzzer_beep1",
    "buzzer_beep4",
    "buzzer_auto",
    "light_on",
    "light_off",
    "both_on",
    "both_off",
    "all_off",
    "auto_enable",
    "auto_disable",
    "led_green",
    "led_yellow",
    "led_red",
    "led_green_on",
    "led_green_off",
    "led_green_auto",
    "led_green_blink",
    "led_green_test",
    "led_yellow_on",
    "led_yellow_off",
    "led_yellow_auto",
    "led_yellow_blink",
    "led_yellow_test",
    "led_red_on",
    "led_red_off",
    "led_red_auto",
    "led_red_blink",
    "led_red_test",
    "led_all_on",
    "led_all_off",
    "led_all_auto",
    "led_all_sequence",
    "test_led_green",
    "test_led_yellow",
    "test_led_red",
    "oled_on",
    "oled_off",
    "oled_prev",
    "oled_next",
    "oled_auto",
    "oled_page_0",
    "oled_page_1",
    "oled_page_2",
    "oled_page_3",
    "oled_page_4",
    "query_temperature",
    "query_humidity",
    "query_mq135",
    "query_mq2",
    "query_air_quality",
    "query_motion",
    "query_last_motion",
    "query_fan_status",
    "query_light_status",
    "query_lights_status",
    "query_esp32_status",
    "query_arduino_status",
    "query_status",
    "send_report_phone",
    "telegram_today_summary",
    "telegram_pause_routine",
    "telegram_resume_routine",
    "show_alerts",
    "show_history",
    "export_report",
    "open_dashboard",
    "stop_speaking",
    "repeat_last",
    "explain_detail",
    "explain_brief",
    "cancel_request",
    "greeting",
    "laptop_battery",
    "laptop_cpu",
    "laptop_ram",
    "laptop_storage",
    "laptop_wifi",
    "laptop_brightness_up",
    "laptop_brightness_down",
    "laptop_screenshot",
    "laptop_internet",
    "laptop_set_timer",
    "laptop_set_reminder",
    "laptop_read_report",
    "laptop_open_explorer",
    "laptop_open_arduino",
    "laptop_open_edge",
    "laptop_open_word",
    "laptop_open_excel",
    "laptop_open_powerpoint",
    "laptop_open_chrome",
    "laptop_open_youtube",
    "laptop_open_calculator",
    "laptop_open_notepad",
    "laptop_open_vscode",
    "laptop_open_antigravity",
    "laptop_open_project_folder",
    "laptop_search_google",
    "laptop_search_youtube",
    "memory_remember",
    "memory_recall",
    "memory_forget",
    "memory_clear",
    "voice_set_male",
    "voice_set_female",
    "task_execute",
    "laptop_play_music",
    "laptop_media_toggle",
    "laptop_volume_up",
    "laptop_volume_down",
    "laptop_mute_toggle",
    "tell_time_date",
    "clarify_request",
    "general_chat",
]

_WORD_NUMBERS: dict[str, int] = {
    "one": 1,
    "a": 1,
    "an": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "fifteen": 15,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "forty-five": 45,
    "forty five": 45,
    "sixty": 60,
}


@dataclass
class ParsedCommand:
    intent: IntentType
    language: str
    wake_word_detected: bool
    cleaned_text: str
    is_hardware_action: bool
    is_laptop_action: bool = False
    argument: str = ""
    duration_seconds: int | None = None
    delayed: bool = False
    priority: int = 4


def detect_language(text: str) -> str:
    """Detect script or common Romanized tokens among English (en), Kannada (kn), and Hindi (hi)."""
    if re.search(r"[\u0C80-\u0CFF]", text):
        return "kn"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    low = text.lower()
    if any(w in low for w in ("namaskara", "hegidira", "roominalli", "thapamana")):
        return "kn"
    if any(w in low for w in ("namaste", "kaisa hai", "chalu karo", "band karo", "kholo")):
        return "hi"
    return "en"


def strip_wake_word(text: str, wake_word: str = "hey jarvis") -> tuple[bool, str]:
    lowered = text.strip().lower()
    aliases = [
        re.escape(wake_word),
        r"activate\s+jarvis",
        r"hello\s+jarvis",
        r"hey\s+jarvis",
        r"jarvis",
        r"ಹೇ\s*ಜಾರ್ವಿಸ್",
        r"ಜಾರ್ವಿಸ್",
        r"हे\s*जार्विस",
        r"जार्विस",
        r"hey\s+nova",
        r"nova",
        r"ಹೇ\s*ನೋವಾ",
        r"ನೋವಾ",
        r"हे\s*नोवा",
        r"नोवा",
    ]
    pattern = rf"^(?:{'|'.join(aliases)})[\s,.:!?-]*"
    match = re.match(pattern, lowered, flags=re.IGNORECASE)
    if match:
        cleaned = text.strip()[match.end():].strip()
        return True, cleaned
    return False, text.strip()


def _extract_after(text: str, prefixes: list[str]) -> str:
    low = text.lower().strip()
    for p in prefixes:
        idx = low.find(p)
        if idx != -1:
            return text[idx + len(p):].strip(" :?!.")
    return ""


def extract_duration_seconds(text: str) -> tuple[int | None, bool]:
    """Parse 'for five minutes', 'for 10 min', 'after ten minutes', 'for 30 seconds'."""
    low = text.lower()
    m = re.search(
        r"\b(for|after|in)\s+(\d+|forty[- ]five|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty|sixty|an?|)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)\b",
        low,
    )
    if not m:
        return None, False
    prep, num_tok, unit = m.group(1), m.group(2).strip(), m.group(3)
    if not num_tok:
        val = 1
    elif num_tok.isdigit():
        val = int(num_tok)
    else:
        val = _WORD_NUMBERS.get(num_tok, 0)
    if val <= 0:
        return None, False
    if unit.startswith("h"):
        secs = val * 3600
    elif unit.startswith("m"):
        secs = val * 60
    else:
        secs = val
    secs = max(5, min(secs, 43200))
    return secs, (prep in ("after", "in"))


def parse_command(raw_text: str, wake_word: str = "hey jarvis") -> ParsedCommand:
    """
    Parse user voice/text transcript into a strict allowlisted intent.
    Never returns arbitrary shell commands or dynamic code execution.
    """
    lang = detect_language(raw_text)
    woke, cleaned = strip_wake_word(raw_text, wake_word)
    t = cleaned.lower().strip(" .?!,")
    dur_s, is_delayed = extract_duration_seconds(t)

    # Pure wake-word activation ("Hey Jarvis", "Jarvis", "Hello Jarvis", "Activate Jarvis")
    if not t and woke:
        return ParsedCommand("wake_activate", lang, True, cleaned, False, priority=4)

    # Negation safety guard BEFORE any actuator trigger ("Do not turn on the fan")
    if has_negation_guard(t) and any(
        w in t for w in ("fan", "light", "led", "buzzer", "alarm", "relay", "oled", "पंखा", "लाइट", "ಫ್ಯಾನ್", "ಲೈಟ್")
    ):
        return ParsedCommand("negated_blocked", lang, woke, cleaned, False, priority=2)

    # Session controls
    if any(k in t for k in ("stay active", "stay awake", "keep listening", "extend session")):
        return ParsedCommand("session_extend", lang, woke, cleaned, False, priority=4)
    if any(k in t for k in ("go to sleep", "enter standby", "standby mode", "sleep now")):
        return ParsedCommand("session_sleep", lang, woke, cleaned, False, priority=1)

    # Priority 1: Emergency acknowledgement & Buzzer silence BEFORE generic rules
    if any(k in t for k in ("acknowledge emergency", "clear emergency", "emergency acknowledged", "dismiss emergency")):
        return ParsedCommand("emergency_ack", lang, woke, cleaned, True, priority=1)

    # Hassil fast local grammar matching (exact structured smart-home & laptop intents)
    hassil_hit = recognize_with_hassil(t)
    if hassil_hit:
        is_hw = hassil_hit.startswith(("oled_", "led_", "test_led_")) or hassil_hit == "emergency_ack"
        is_lap = hassil_hit.startswith("laptop_")
        return ParsedCommand(
            hassil_hit,  # type: ignore[arg-type]
            lang,
            woke,
            cleaned,
            is_hw,
            is_lap,
            priority=priority_of_intent(hassil_hit),
        )

    # Natural personal memory & reminders / timers (Priority 4)
    if re.match(r"^(?:please\s+)?remember\b", t):
        return ParsedCommand("memory_remember", lang, woke, cleaned, False, False, cleaned, priority=4)
    if re.match(r"^(?:please\s+)?forget\b", t):
        return ParsedCommand("memory_forget", lang, woke, cleaned, False, False, cleaned, priority=4)
    if "what do you remember" in t or "show my memories" in t:
        return ParsedCommand("memory_recall", lang, woke, cleaned, False, False, priority=4)
    if "clear conversation history" in t or "clear my conversation history" in t or "clear chat history" in t:
        return ParsedCommand("memory_clear", lang, woke, cleaned, False, False, priority=4)
    if "set a timer" in t or "set timer" in t or "start timer" in t:
        return ParsedCommand("laptop_set_timer", lang, woke, cleaned, False, True, cleaned, dur_s or 60, priority=4)
    if "remind me" in t or "set a reminder" in t or "set reminder" in t:
        rem_txt = _extract_after(cleaned, ["remind me to", "remind me about", "remind me", "set a reminder to", "set reminder"]) or cleaned
        return ParsedCommand("laptop_set_reminder", lang, woke, cleaned, False, True, rem_txt, dur_s or 300, priority=4)

    # Telegram phone report, pause/resume & alert queries (Priority 3)
    if any(k in t for k in ("pause routine notifications", "pause notifications", "pause routine alerts", "mute notifications")):
        return ParsedCommand("telegram_pause_routine", lang, woke, cleaned, False, priority=3)
    if any(k in t for k in ("resume notifications", "resume routine notifications", "unpause notifications")):
        return ParsedCommand("telegram_resume_routine", lang, woke, cleaned, False, priority=3)
    if any(k in t for k in ("today's summary", "todays summary", "send today summary", "send summary")):
        return ParsedCommand("telegram_today_summary", lang, woke, cleaned, False, priority=3)
    if ("telegram" in t or "to my phone" in t or "send report" in t or "send the report" in t) and any(k in t for k in ("report", "status", "summary", "notify")):
        return ParsedCommand("send_report_phone", lang, woke, cleaned, False, priority=3)
    if any(k in t for k in ("active alerts", "any alerts", "show alerts", "check alerts")):
        return ParsedCommand("show_alerts", lang, woke, cleaned, False, priority=3)

    # Status questions for all LEDs & Lights ("Which lights are currently on?") BEFORE single switches
    if any(k in t for k in ("which lights", "which leds", "which light", "what lights", "lights status", "leds status")):
        return ParsedCommand("query_lights_status", lang, woke, cleaned, False, priority=3)

    # Restore automatic lighting (all 3 LEDs) vs motion lighting (Yellow GPIO23)
    if any(k in t for k in ("restore automatic lighting", "restore auto lighting", "all leds auto", "all lights auto", "restore all lights")):
        return ParsedCommand("led_all_auto", lang, woke, cleaned, True, priority=2)

    # Independent & Group Tri-LED controls (Green GPIO18, Yellow GPIO23, Red GPIO19, All)
    has_led_or_light = any(k in t for k in ("light", "lights", "led", "leds", "indicator", "indicators"))
    if has_led_or_light and ("sequence" in t or "all three" in t or "all leds" in t or "all lights" in t or "all indicators" in t or "every light" in t or "every led" in t):
        if "sequence" in t or "test" in t:
            return ParsedCommand("led_all_sequence", lang, woke, cleaned, True, priority=2)
        if any(k in t for k in ("auto", "automatic", "restore")):
            return ParsedCommand("led_all_auto", lang, woke, cleaned, True, priority=2)
        if any(k in t for k in ("off", "stop", "disable")):
            return ParsedCommand("led_all_off", lang, woke, cleaned, True, priority=2)
        if any(k in t for k in ("on", "start", "enable")):
            return ParsedCommand("led_all_on", lang, woke, cleaned, True, priority=2)

    if any(k in t for k in ("green led", "red led", "yellow led")) and t in ("green led", "red led", "yellow led", "set green led", "set yellow led", "set red led", "test green led", "test yellow led", "test red led"):
        is_test = "test" in t
        if "green" in t:
            return ParsedCommand("test_led_green" if is_test else "led_green", lang, woke, cleaned, True, priority=2)
        if "yellow" in t:
            return ParsedCommand("test_led_yellow" if is_test else "led_yellow", lang, woke, cleaned, True, priority=2)
        if "red" in t:
            return ParsedCommand("test_led_red" if is_test else "led_red", lang, woke, cleaned, True, priority=2)
    if has_led_or_light and any(c in t for c in ("green", "yellow", "red")):
        ch = "green" if "green" in t else ("yellow" if "yellow" in t else "red")
        if "blink" in t or "flash" in t:
            return ParsedCommand(f"led_{ch}_blink", lang, woke, cleaned, True, priority=2)  # type: ignore[arg-type]
        if "test" in t:
            return ParsedCommand(f"led_{ch}_test", lang, woke, cleaned, True, priority=2)  # type: ignore[arg-type]
        if any(k in t for k in ("auto", "automatic")):
            return ParsedCommand(f"led_{ch}_auto", lang, woke, cleaned, True, priority=2)  # type: ignore[arg-type]
        if any(k in t for k in ("turn off", "switch off", "off", "disable")):
            return ParsedCommand(f"led_{ch}_off", lang, woke, cleaned, True, priority=2)  # type: ignore[arg-type]
        if any(k in t for k in ("turn on", "switch on", "on", "enable")):
            return ParsedCommand(f"led_{ch}_on", lang, woke, cleaned, True, priority=2)  # type: ignore[arg-type]
        return ParsedCommand(f"led_{ch}_on", lang, woke, cleaned, True, priority=2)  # type: ignore[arg-type]
    if "oled" in t or "display rotation" in t:
        if "auto" in t or "rotation" in t:
            return ParsedCommand("oled_auto", lang, woke, cleaned, True, priority=2)
        if "prev" in t or "back" in t:
            return ParsedCommand("oled_prev", lang, woke, cleaned, True, priority=2)
        if "next" in t or "switch" in t or "change" in t:
            return ParsedCommand("oled_next", lang, woke, cleaned, True, priority=2)
        if "temp" in t or "hum" in t or "env" in t:
            return ParsedCommand("oled_page_0", lang, woke, cleaned, True, priority=2)
        if "gas" in t or "air" in t or "mq" in t:
            return ParsedCommand("oled_page_2", lang, woke, cleaned, True, priority=2)
        if "motion" in t or "light" in t:
            return ParsedCommand("oled_page_1", lang, woke, cleaned, True, priority=2)
        if "fan" in t:
            return ParsedCommand("oled_page_3", lang, woke, cleaned, True, priority=2)
        if "off" in t:
            return ParsedCommand("oled_off", lang, woke, cleaned, True, priority=2)
        if re.search(r"\b(?:turn|switch)\s+on\b|\boled\s+on\b|\bwake\b", t):
            return ParsedCommand("oled_on", lang, woke, cleaned, True, priority=2)
        return ParsedCommand("oled_next", lang, woke, cleaned, True, priority=2)

    # Buzzer & Alarm voice controls BEFORE generic "silence" stop-speaking rule
    has_buzzer_word = any(k in t for k in ("buzzer", "alarm", "siren", "beep", "बजर", "अलार्म", "ಬಜರ್", "ಅಲಾರಾಂ"))
    if has_buzzer_word:
        if any(k in t for k in ("silence", "mute", "quiet", "acknowledge", "चुप", "म्यूट", "ಮ್ಯೂಟ್", "ನಿಲ್ಲಿಸಿ")):
            return ParsedCommand("buzzer_silence", lang, woke, cleaned, True)
        if any(k in t for k in ("auto", "automatic")):
            return ParsedCommand("buzzer_auto", lang, woke, cleaned, True)
        if "four" in t or "4" in t:
            return ParsedCommand("buzzer_beep4", lang, woke, cleaned, True)
        if "once" in t or "one time" in t or "single" in t or "1 beep" in t:
            return ParsedCommand("buzzer_beep1", lang, woke, cleaned, True)
        if any(k in t for k in ("test", "beep", "check", "three", "टेस्ट", "ಬಿಪ್", "ಪರೀಕ್ಷಿಸು")):
            return ParsedCommand("buzzer_test", lang, woke, cleaned, True)
        if any(k in t for k in ("turn off", "switch off", "off", "stop", "disable", "बंद", "ಆಫ್")):
            return ParsedCommand("buzzer_off", lang, woke, cleaned, True)
        if any(k in t for k in ("turn on", "switch on", "on", "start", "enable", "sound", "चालू", "ಆನ್")):
            return ParsedCommand("buzzer_on", lang, woke, cleaned, True)

    # Conversation helpers (repeat / explain depth / cancel)
    if t in ("repeat that", "say that again", "repeat", "what did you say"):
        return ParsedCommand("repeat_last", lang, woke, cleaned, False, priority=4)
    if any(k in t for k in ("explain in detail", "give detail", "elaborate", "full explanation")):
        return ParsedCommand("explain_detail", lang, woke, cleaned, False, priority=4)
    if any(k in t for k in ("explain briefly", "be brief", "short answer", "summarize")):
        return ParsedCommand("explain_brief", lang, woke, cleaned, False, priority=4)
    if t in ("cancel", "cancel that", "never mind", "nevermind"):
        return ParsedCommand("cancel_request", lang, woke, cleaned, False, priority=1)

    # Stop speaking immediately
    if any(k in t for k in ["stop speaking", "stop talking", "be quiet", "silence", "चुप रहो", "बोलना बंद", "ಮಾತನಾಡುವುದನ್ನು ನಿಲ್ಲಿಸಿ"]):
        return ParsedCommand("stop_speaking", lang, woke, cleaned, False)

    # Voice gender switches ("Switch to female voice" / "Switch to male voice")
    if any(k in t for k in ("switch to female", "use female voice", "female voice", "neerja voice", "zira voice")):
        return ParsedCommand("voice_set_female", lang, woke, cleaned, False, priority=4)
    if any(k in t for k in ("switch to male", "use male voice", "male voice", "prabhat voice", "david voice")):
        return ParsedCommand("voice_set_male", lang, woke, cleaned, False, priority=4)

    # Greetings
    if t in ("hi", "hello", "hey", "good morning", "good afternoon", "good evening", "namaste", "namaskara", "ಹಲೋ", "ನಮಸ್ಕಾರ", "नमस्ते"):
        return ParsedCommand("greeting", lang, woke, cleaned, False)

    # History & Export
    if any(k in t for k in ["export today", "export report", "export csv", "download report", "डाउनलोड रिपोर्ट", "ವರದಿ ಡೌನ್‌ಲೋಡ್"]):
        return ParsedCommand("export_report", lang, woke, cleaned, False)
    if any(k in t for k in ["sensor history", "today's history", "todays history", "show history", "history"]):
        return ParsedCommand("show_history", lang, woke, cleaned, False)

    # Open dashboard
    if any(k in t for k in [
        "open dashboard", "open the dashboard", "open my dashboard",
        "open jarvis dashboard", "open nova dashboard", "show dashboard",
        "डैशबोर्ड खोलो", "ಡ್ಯಾಶ್‌ಬೋರ್ಡ್ ತೆರೆ",
    ]):
        return ParsedCommand("open_dashboard", lang, woke, cleaned, False)

    # Time & Date
    if any(k in t for k in [
        "what time", "what is the time", "what's the time", "current time", "tell time",
        "tell me the time", "time and date", "what is the date", "today's date",
        "समय क्या", "ಸಮಯ ಎಷ್ಟು",
    ]):
        return ParsedCommand("tell_time_date", lang, woke, cleaned, False, priority=4)

    # Laptop Automation (Strictly Allowlisted)
    if any(k in t for k in ["search google for", "google search", "search google"]):
        q = _extract_after(cleaned, ["search google for", "google search for", "search google", "google search"])
        return ParsedCommand("laptop_search_google", lang, woke, cleaned, False, True, q)

    if any(k in t for k in ["search youtube for", "youtube search", "search youtube"]) and "open youtube" not in t and "launch youtube" not in t:
        q = _extract_after(cleaned, ["search youtube for", "youtube search for", "search youtube", "youtube search"])
        return ParsedCommand("laptop_search_youtube", lang, woke, cleaned, False, True, q)

    # Multi-step / verified TaskPlanner tasks (Notepad+write, Calculator+compute, Open YouTube+search, Play video, Set volume X%, Reminders)
    from voice_assistant.task_planner import TaskPlanner as _TP

    _fast_plan = _TP.plan_fast(cleaned)
    if _fast_plan.is_task:
        return ParsedCommand("task_execute", lang, woke, cleaned, False, True, cleaned, priority=4)

    if any(k in t for k in ["play music", "play song", "play audio", "gaana chalao", "गाना चलाओ", "ಹಾಡು ಹಾಕು"]) or t.startswith("play "):
        q = _extract_after(cleaned, ["play music", "play song", "play audio", "play"])
        return ParsedCommand("laptop_play_music", lang, woke, cleaned, False, True, q)

    if any(k in t for k in ["pause music", "pause media", "resume media", "resume music", "play pause", "pause video", "resume video"]):
        return ParsedCommand("laptop_media_toggle", lang, woke, cleaned, False, True)

    if any(k in t for k in ["increase volume", "volume up", "louder", "आवाज बढ़ाओ", "ವಾಲ್ಯೂಮ್ ಜಾಸ್ತಿ"]):
        return ParsedCommand("laptop_volume_up", lang, woke, cleaned, False, True)

    if any(k in t for k in ["decrease volume", "volume down", "quieter", "lower volume", "आवाज कम", "ವಾಲ್ಯೂಮ್ ಕಡಿಮೆ"]):
        return ParsedCommand("laptop_volume_down", lang, woke, cleaned, False, True)

    if any(k in t for k in ["mute audio", "unmute audio", "mute sound", "unmute sound", "mute laptop", "unmute laptop"]):
        return ParsedCommand("laptop_mute_toggle", lang, woke, cleaned, False, True)

    if "open chrome" in t or "launch chrome" in t:
        return ParsedCommand("laptop_open_chrome", lang, woke, cleaned, False, True, priority=4)
    if "open youtube" in t or "launch youtube" in t:
        return ParsedCommand("laptop_open_youtube", lang, woke, cleaned, False, True, priority=4)
    if "open calculator" in t or "open calc" in t:
        return ParsedCommand("laptop_open_calculator", lang, woke, cleaned, False, True, priority=4)
    if "open notepad" in t:
        return ParsedCommand("laptop_open_notepad", lang, woke, cleaned, False, True, priority=4)
    if "open vs code" in t or "open vscode" in t:
        return ParsedCommand("laptop_open_vscode", lang, woke, cleaned, False, True, priority=4)
    if "open antigravity" in t:
        return ParsedCommand("laptop_open_antigravity", lang, woke, cleaned, False, True, priority=4)
    if "open project folder" in t or "open my project folder" in t or "open smartroom folder" in t:
        return ParsedCommand("laptop_open_project_folder", lang, woke, cleaned, False, True, priority=4)
    if "open file explorer" in t or "open explorer" in t:
        return ParsedCommand("laptop_open_explorer", lang, woke, cleaned, False, True, priority=4)
    if "open arduino" in t:
        return ParsedCommand("laptop_open_arduino", lang, woke, cleaned, False, True, priority=4)
    if "open edge" in t or "launch edge" in t or "microsoft edge" in t:
        return ParsedCommand("laptop_open_edge", lang, woke, cleaned, False, True, priority=4)
    if "open word" in t or "microsoft word" in t:
        return ParsedCommand("laptop_open_word", lang, woke, cleaned, False, True, priority=4)
    if "open excel" in t or "microsoft excel" in t:
        return ParsedCommand("laptop_open_excel", lang, woke, cleaned, False, True, priority=4)
    if "open powerpoint" in t or "microsoft powerpoint" in t:
        return ParsedCommand("laptop_open_powerpoint", lang, woke, cleaned, False, True, priority=4)
    if any(k in t for k in ("available storage", "disk space", "check storage", "free space")):
        return ParsedCommand("laptop_storage", lang, woke, cleaned, False, True, priority=4)
    if any(k in t for k in ("check wifi", "check wi-fi", "check wi fi", "wifi status", "wi-fi status", "which wifi", "wifi connected", "my wifi")) or t in ("wifi", "wi-fi", "wi fi"):
        return ParsedCommand("laptop_wifi", lang, woke, cleaned, False, True, priority=4)
    if any(k in t for k in ("increase brightness", "brightness up", "brighter screen")):
        return ParsedCommand("laptop_brightness_up", lang, woke, cleaned, False, True, priority=4)
    if any(k in t for k in ("decrease brightness", "brightness down", "dim screen", "lower brightness")):
        return ParsedCommand("laptop_brightness_down", lang, woke, cleaned, False, True, priority=4)
    if any(k in t for k in ("take screenshot", "screen capture", "capture screen", "take a screenshot")):
        return ParsedCommand("laptop_screenshot", lang, woke, cleaned, False, True, priority=4)
    if any(k in t for k in ("battery level", "laptop battery", "check battery", "battery percentage")):
        return ParsedCommand("laptop_battery", lang, woke, cleaned, False, True, priority=4)
    if any(k in t for k in ("cpu usage", "check cpu", "processor load")):
        return ParsedCommand("laptop_cpu", lang, woke, cleaned, False, True, priority=4)
    if any(k in t for k in ("ram usage", "memory usage", "available ram", "check ram", "laptop ram", "check laptop ram", "system memory")):
        return ParsedCommand("laptop_ram", lang, woke, cleaned, False, True, priority=4)
    if any(k in t for k in ("internet connection", "check internet", "internet working", "am i online")):
        return ParsedCommand("laptop_internet", lang, woke, cleaned, False, True, priority=4)
    if "read latest report" in t or "read last report" in t or "read the latest report" in t:
        return ParsedCommand("laptop_read_report", lang, woke, cleaned, False, True, priority=4)

    # Device tokens
    has_fan = any(k in t for k in ["fan", "पंखा", "फैन", "ಫ್ಯಾನ್", "ಪಂಖ"])
    has_light = any(k in t for k in ["light", "lighting", "led", "lamp", "लाइट", "बत्ती", "ಲೈಟ್", "ದೀಪ"])
    has_on = any(k in t for k in ["turn on", "switch on", "start", "on ", "चालू", "ऑन", "ಆನ್", "ಹಾಕು", "ಚಾಲೂ"]) or t.endswith(" on")
    has_off = any(k in t for k in ["turn off", "switch off", "stop", "off", "बंद", "ऑफ", "ಆಫ್", "ನಿಲ್ಲಿಸು", "ಆರಿಸು"])

    # Status questions for light/fan BEFORE switching verbs (e.g. "Is the light on?", "Is the fan running?")
    is_question = bool(re.match(r"^(?:is|are|check|what\s+is)\b", t)) or "status" in t or "running" in t
    if has_fan and is_question:
        return ParsedCommand("query_fan_status", lang, woke, cleaned, False)
    if has_light and is_question:
        return ParsedCommand("query_light_status", lang, woke, cleaned, False)

    # Combined commands ("Turn on/off both light and fan", "Turn off everything")
    if any(k in t for k in ["turn everything off", "everything off", "all off", "sab band", "सब बंद", "ಎಲ್ಲವನ್ನೂ ಆಫ್", "ಎಲ್ಲಾ ಆಫ್"]):
        return ParsedCommand("all_off", lang, woke, cleaned, True)
    if has_light and has_fan:
        if has_off:
            return ParsedCommand("both_off", lang, woke, cleaned, True, False, "", dur_s, is_delayed)
        if has_on:
            return ParsedCommand("both_on", lang, woke, cleaned, True, False, "", dur_s, is_delayed)

    # Automatic fan controls (check disable BEFORE enable so "disable automatic fan" matches disable)
    if has_fan and any(k in t for k in ("disable automatic", "manual fan", "stop automatic", "turn off automatic")):
        return ParsedCommand("fan_auto_disable", lang, woke, cleaned, True)
    if has_fan and any(k in t for k in ("enable automatic", "automatic fan", "auto fan", "fan auto")):
        return ParsedCommand("fan_auto_enable", lang, woke, cleaned, True)

    # Automatic room / lighting controls
    if any(k in t for k in ["disable automatic", "manual mode", "auto mode off", "automatic mode off", "ऑटो मोड बंद", "ಆಟೋ ಮೋಡ್ ಆಫ್"]):
        return ParsedCommand("auto_disable", lang, woke, cleaned, True)
    if any(k in t for k in ["enable automatic", "automatic lighting", "auto lighting", "automatic room mode", "automatic mode on", "auto mode on", "ऑटो मोड चालू", "ऑटोमैटिक लाइट", "ಆಟೋ ಮೋಡ್ ಆನ್", "ಸ್ವಯಂಚಾಲಿತ ದೀಪ"]):
        return ParsedCommand("auto_enable", lang, woke, cleaned, True)

    # Single device fan/light actions (with optional timed duration)
    if has_fan and has_off:
        return ParsedCommand("fan_off", lang, woke, cleaned, True, False, "", dur_s, is_delayed)
    if has_fan and (has_on or "fan on" in t):
        return ParsedCommand("fan_on", lang, woke, cleaned, True, False, "", dur_s, is_delayed)

    if has_light and has_off:
        return ParsedCommand("light_off", lang, woke, cleaned, True, False, "", dur_s, is_delayed)
    if has_light and (has_on or "light on" in t):
        return ParsedCommand("light_on", lang, woke, cleaned, True, False, "", dur_s, is_delayed)

    # General educational/knowledge questions ('Why does MQ-135 need preheating?', 'Explain DHT22')
    # route straight to AI instead of matching naive sensor substrings unless asking about live room status.
    if re.match(
        r"^(?:why\s+(?:does|do|is|are)|how\s+(?:does|do|can)|explain\b|compare\b|difference\s+between\b|what\s+causes\b|define\b|translate\b)",
        t,
    ) and not any(k in t for k in ("room ", "my room", "right now", "currently")):
        return ParsedCommand("general_chat", lang, woke, cleaned, False)

    # SmartRoom Sensor Queries (Priority 3) — also handle Vosk phonetic 'e s p thirty two'
    if any(k in t for k in (
        "esp32", "esp 32", "e s p 32", "e s p thirty two",
    )) and any(k in t for k in ("connected", "connection", "check", "status", "is ", "chuck", "online")):
        return ParsedCommand("query_esp32_status", lang, woke, cleaned, False, priority=3)
    if any(k in t for k in ("arduino connected", "uno connected", "arduino connection", "check arduino", "check uno", "relay controller", "arduino status")):
        return ParsedCommand("query_arduino_status", lang, woke, cleaned, False, priority=3)

    if any(k in t for k in ["temperature", "temp", "तापमान", "गर्मी", "ತಾಪಮಾನ", "ಬಿಸಿ"]):
        return ParsedCommand("query_temperature", lang, woke, cleaned, False, priority=3)

    if any(k in t for k in ["humidity", "नमी", "ಆರ್ದ್ರತೆ"]):
        return ParsedCommand("query_humidity", lang, woke, cleaned, False, priority=3)

    if any(k in t for k in ("mq-2", "mq2", "smoke", "lpg", "combustible", "धुआं", "ಹೊಗೆ")):
        return ParsedCommand("query_mq2", lang, woke, cleaned, False, priority=3)
    if any(k in t for k in ("mq-135", "mq135")):
        return ParsedCommand("query_mq135", lang, woke, cleaned, False, priority=3)
    if any(k in t for k in ["air quality", "air sensor", "gas", "हवा", "गैस", "ಗಾಳಿ", "ಗ್ಯಾಸ್"]):
        return ParsedCommand("query_air_quality", lang, woke, cleaned, False, priority=3)

    if any(k in t for k in ("when was motion", "last motion", "last time someone")):
        return ParsedCommand("query_last_motion", lang, woke, cleaned, False, priority=3)
    if any(k in t for k in ["motion", "anyone in the room", "anybody", "someone in the room", "occupancy", "कोई कमरे में", "ಯಾರಾದರೂ ರೂಮಿನಲ್ಲಿ", "ರೂಮಿನಲ್ಲಿ ಇದ್ದಾರಾ", "ಚಲನೆ"]):
        return ParsedCommand("query_motion", lang, woke, cleaned, False, priority=3)

    if any(k in t for k in ["status", "room status", "room report", "system status", "स्थिति", "ಸ್ಥಿತಿ", "ವರದಿ"]):
        return ParsedCommand("query_status", lang, woke, cleaned, False, priority=3)

    # Catch clearly incomplete trailing speech fragments immediately instead of slow AI fallback
    incomplete_patterns = (
        r"^(?:tell\s+me|give\s+me|show\s+me|check|what\s+is|what's)(?:\s+(?:my|the|room|a|an|current))?$",
        r".*\b(?:my|the)\s+current$",
    )
    if any(re.match(pat, t) for pat in incomplete_patterns):
        return ParsedCommand("clarify_request", lang, woke, cleaned, False)

    return ParsedCommand("general_chat", lang, woke, cleaned, False)


def parse_compound_commands(raw_text: str, wake_word: str = "hey jarvis") -> list[ParsedCommand]:
    """
    Parse single or compound multi-command sentences cleanly, e.g.:
      'JARVIS, turn on the fan and tell me the room temperature.'
      'Turn on the light and do not turn on the fan'
    Preserves unified phrases like 'turn on both light and fan', 'time and date', 'search ...'.
    """
    lang = detect_language(raw_text)
    woke, cleaned = strip_wake_word(raw_text, wake_word)
    low = cleaned.lower().strip()

    no_split_markers = (
        "both ",
        "time and date",
        "search google",
        "search youtube",
        "remember ",
        "mute and unmute",
        "fan and light",
        "light and fan",
    )
    if not cleaned or any(m in low for m in no_split_markers):
        return [parse_command(raw_text, wake_word)]

    clauses = [
        c.strip(" .?!,")
        for c in re.split(r"\s+(?:and\s+also|and\s+then|then|also|and|but)\s+", cleaned, flags=re.IGNORECASE)
        if c.strip(" .?!,")
    ]
    if len(clauses) <= 1:
        return [parse_command(raw_text, wake_word)]

    parsed_list = [parse_command(c, wake_word) for c in clauses]
    # Keep atomic parse if any clause collapses into general_chat while full string had a valid deterministic intent
    full_single = parse_command(raw_text, wake_word)
    if any(p.intent == "general_chat" for p in parsed_list) and full_single.intent != "general_chat":
        return [full_single]
    if parsed_list:
        parsed_list[0].wake_word_detected = parsed_list[0].wake_word_detected or woke
        parsed_list[0].language = lang
    return parsed_list
