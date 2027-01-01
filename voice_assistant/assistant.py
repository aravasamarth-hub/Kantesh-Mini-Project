"""JARVIS AI Personal Assistant — Contextual, 'Sir' persona, Hybrid Offline/Online AI & SmartRoom intelligence."""

from __future__ import annotations

import ctypes
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from backend.config import Settings
from voice_assistant.ai_engine import AIResult, AIEngine
from voice_assistant.command_parser import ParsedCommand, parse_command
from voice_assistant.speech_recognition import OfflineSTT
from voice_assistant.speech_output import OfflineTTS
from voice_assistant.task_executor import TaskExecutor
from voice_assistant.wake_word import OpenWakeWordDetector


class _MEMSTAT(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def get_system_resource_snapshot() -> dict[str, Any]:
    try:
        mem = _MEMSTAT()
        mem.dwLength = ctypes.sizeof(_MEMSTAT)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
        return {
            "cpu_cores": os.cpu_count(),
            "ram_total_mb": round(mem.ullTotalPhys / (1024**2), 1),
            "ram_avail_mb": round(mem.ullAvailPhys / (1024**2), 1),
            "ram_used_pct": float(mem.dwMemoryLoad),
        }
    except Exception:
        return {"cpu_cores": os.cpu_count()}


class NovaAssistant:
    """
    Coordinates deterministic SmartRoom + laptop commands, multilingual 'Sir' replies,
    contextual follow-ups, SQLite personal memory, lazy local Ollama (qwen2.5:3b),
    and optional free-tier online AI without ever allowing AI to run shell/GPIO commands.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.tts = OfflineTTS(
            enabled=settings.nova_tts_enabled,
            rate=settings.nova_tts_rate,
            volume=settings.nova_tts_volume,
            voice_gender=settings.nova_tts_voice_gender,
        )
        root = Path(__file__).resolve().parent.parent
        en_p = Path(settings.nova_vosk_model_en)
        en_in_p = root / "models/vosk-model-small-en-in-0.4"
        en_us_p = root / "models/vosk-model-small-en-us-0.15"
        hi_p = Path(settings.nova_vosk_model_hi)
        resolved_en = en_p if en_p.is_absolute() else root / en_p
        stt_models: dict[str, Path] = {
            "en": resolved_en,
            "hi": hi_p if hi_p.is_absolute() else root / hi_p,
        }
        if en_in_p.exists():
            stt_models["en-in"] = en_in_p
        if en_us_p.exists():
            stt_models["en-us"] = en_us_p
        self.stt = OfflineSTT(stt_models)
        self.wake_detector = OpenWakeWordDetector(threshold=0.5)
        self.ai_engine = AIEngine(settings)
        self.task_executor = TaskExecutor(dry_run=False)

    def _ollama_model_available(self) -> dict[str, Any]:
        try:
            r = httpx.get(f"{self.settings.ollama_base_url.rstrip('/')}/api/tags", timeout=1.2)
            if r.status_code != 200:
                return {"reachable": False, "model": self.settings.ollama_model, "ready": False}
            models = [m.get("name", "") for m in r.json().get("models", [])]
            ready = any(self.settings.ollama_model in name for name in models)
            return {
                "reachable": True,
                "model": self.settings.ollama_model,
                "ready": ready,
                "recommended_for_8gb_ram": "qwen2.5:3b (~1.8 GB quantized)",
                "installed": models,
            }
        except Exception:
            return {"reachable": False, "model": self.settings.ollama_model, "ready": False}

    def capabilities(self) -> dict[str, Any]:
        online_configured = any(
            self.ai_engine.is_provider_configured(p)
            for p in ("gemini", "groq", "openrouter", "openai")
        )
        return {
            "stt": self.stt.status(),
            "tts": self.tts.capabilities(),
            "wake_word": self.settings.nova_wake_word,
            "wake_word_enabled": self.settings.nova_wake_word_enabled,
            "wake_word_engine": self.wake_detector.status(),
            "address_as": self.settings.nova_address_user,
            "system": get_system_resource_snapshot(),
            "local_ai": self.ai_engine.get_cached_ollama_status(),
            "online_ai_configured": online_configured,
            "ai_provider": self.settings.ai_preferred_provider,
            "ai_mode": self.settings.ai_mode,
        }

    def parse(self, text: str) -> ParsedCommand:
        return parse_command(text, wake_word=self.settings.nova_wake_word)

    @staticmethod
    def build_room_suggestion(state: dict[str, Any], language: str, addr: str = "Sir") -> str:
        t = state.get("temperature_c")
        is_sim = bool(state.get("is_simulated"))
        uno_ok = bool(state.get("uno_connected"))
        if t is not None and t >= 30.0 and not uno_ok and not is_sim:
            if language == "hi":
                return f"सुझाव: कमरे का तापमान {t:.1f}°C है और रिले कंट्रोलर ऑफ़लाइन है।"
            if language == "kn":
                return f"ಸೂಚನೆ: ತಾಪಮಾನ {t:.1f}°C ಇದೆ ಆದರೆ ರಿಲೇ ಆಫ್‌ಲೈನ್ ಆಗಿದೆ."
            return f"Note: room temperature is {t:.1f}°C and the fan relay controller is offline."
        return ""

    @staticmethod
    def format_sensor_or_action_reply(
        intent: str,
        language: str,
        state: dict[str, Any],
        address_as: str = "Sir",
        detailed: bool = False,
    ) -> str:
        """Deterministic, truthful 'Sir' replies without fabricated sensor readings."""
        s = address_as or "Sir"
        is_sim = bool(state.get("is_simulated"))
        sim_tag = " (Simulation mode active)" if is_sim else ""

        if intent == "wake_activate":
            if language == "hi":
                return "जी सर, मैं सुन रहा हूँ।"
            if language == "kn":
                return "ಹೌದು ಸರ್, ನಾನು ಕೇಳುತ್ತಿದ್ದೇನೆ."
            return "Yes Sir, I am listening."

        if intent == "negated_blocked":
            return f"Understood, {s}. Because your instruction included a negation, I will not activate any hardware device."

        if intent == "emergency_ack":
            return f"Emergency alert acknowledged and local alarm silenced, {s}. Hardware monitoring continues."

        if intent in ("oled_on", "oled_off", "oled_prev", "oled_next", "oled_auto", "oled_page_0", "oled_page_1", "oled_page_2", "oled_page_3", "oled_page_4"):
            if not state.get("esp32_connected") and not is_sim:
                return f"Cannot update the OLED display because ESP32 is offline, {s}."
            desc = {
                "oled_on": "turned ON",
                "oled_off": "turned OFF",
                "oled_prev": "switched to the previous page",
                "oled_next": "switched to the next page",
                "oled_auto": "resumed automatic 5-page rotation",
                "oled_page_0": "set to Environment (Temp/Humidity)",
                "oled_page_1": "set to Motion & Lighting",
                "oled_page_2": "set to Air Quality (Uncalibrated)",
                "oled_page_3": "set to Fan Relay & Connectivity",
                "oled_page_4": "set to JARVIS System Status",
            }[intent]
            return f"OLED display {desc}, {s}."

        if intent in ("led_green", "led_yellow", "led_red", "test_led_green", "test_led_yellow", "test_led_red"):
            if not state.get("esp32_connected") and not is_sim:
                return f"Cannot drive the ESP32 indicator LEDs because ESP32 is offline, {s}."
            color = "Green (GPIO18)" if "green" in intent else ("Yellow (GPIO23)" if "yellow" in intent else "Red (GPIO19)")
            act = "Testing (3s)" if intent.startswith("test_") else "Turned ON"
            return f"{act} {color}, {s}."

        if intent.startswith(("led_green_", "led_yellow_", "led_red_", "led_all_")):
            if not state.get("esp32_connected") and not is_sim:
                return f"Cannot control ESP32 lights because ESP32 is offline, {s}."
            _, ch, act = intent.split("_", 2)
            names = {
                "green": "Green indicator LED (GPIO18)",
                "yellow": "Yellow room light (GPIO23)",
                "red": "Red emergency indicator (GPIO19)",
                "all": "all three LEDs",
            }
            if act == "auto":
                return f"Restored automatic mode for {names[ch]}, {s}."
            if act == "blink":
                return f"Blinking {names[ch]} in manual test mode, {s}."
            if act == "test":
                return f"Testing {names[ch]} for 3 seconds before restoring previous mode, {s}."
            if act == "sequence":
                return f"Running sequential Green, Yellow, Red LED test, {s}."
            note = " (manual test indicator)" if ch == "red" and act == "on" else ""
            return f"Turned {act.upper()} {names[ch]}{note}, {s}."

        if intent == "query_lights_status":
            if not state.get("esp32_connected") and not is_sim:
                return f"ESP32 is disconnected, {s}, so physical LED states are unavailable."
            active = []
            if state.get("green_led_on"):
                active.append(f"Green ({state.get('green_led_mode', 'AUTO')})")
            if state.get("yellow_led_on") or state.get("light_on"):
                active.append(f"Yellow room light ({state.get('yellow_led_mode', 'AUTO')})")
            if state.get("red_led_on"):
                rm = "EMERGENCY" if (state.get("emergency_active") or state.get("mq_alert")) else state.get("red_led_mode", "MANUAL")
                active.append(f"Red ({rm})")
            if not active:
                return f"All three LEDs (Green, Yellow, Red) are currently OFF, {s}."
            return f"Currently active lights, {s}: {', '.join(active)}."

        if intent == "query_esp32_status":
            if is_sim:
                return f"Running in simulation mode right now, {s}; physical ESP32 COM4 monitoring is paused."
            if state.get("esp32_connected"):
                return f"ESP32 sensor node is ONLINE on {state.get('esp32_port') or 'COM4'}, {s}."
            return f"ESP32 is currently OFFLINE, {s} ({state.get('hardware_error') or 'USB disconnected'}). Local JARVIS features remain active."

        if intent == "query_arduino_status":
            if is_sim:
                return f"Running in simulation mode, {s}; physical Arduino UNO COM3 is paused."
            if state.get("uno_connected"):
                lock_msg = "safety locked OFF" if state.get("actuator_locked", True) else "unlocked"
                return f"Arduino UNO relay controller is ONLINE on {state.get('uno_port') or 'COM3'} ({lock_msg}, no D2 feedback), {s}."
            return f"Arduino UNO relay controller is OFFLINE, {s} ({state.get('uno_error') or 'USB disconnected'})."

        if intent == "query_mq2":
            m2 = state.get("mq2_raw")
            m2p = state.get("mq2_relative_pct")
            if m2 is None or m2p is None:
                return f"MQ-2 combustible gas/smoke sensor reading is currently unavailable or not connected on ESP32 ADC, {s}."
            return (
                f"Uncalibrated MQ-2 reading is {m2} of 4095 ({m2p:.1f}% relative), {s}. "
                "This tracks relative combustible smoke/gas changes only and is not calibrated ppm."
            )

        if intent == "query_mq135":
            return NovaAssistant.format_sensor_or_action_reply("query_air_quality", language, state, s, detailed=detailed)

        if intent == "session_extend":
            if language == "hi":
                return "जी सर, सक्रिय सत्र अगले 10 मिनट के लिए बढ़ा दिया गया है।"
            if language == "kn":
                return "ಸರಿ ಸರ್, ಸಕ್ರಿಯ ಅವಧಿಯನ್ನು ಇನ್ನೂ 10 ನಿಮಿಷ ವಿಸ್ತರಿಸಲಾಗಿದೆ."
            return f"Staying active for another 10 minutes, {s}."

        if intent == "session_sleep":
            return "Sir, I am entering standby mode."

        if intent == "clarify_request":
            if language == "hi":
                return "सर, कृपया स्पष्ट करें कि आप किस रीडिंग या कमांड के बारे में पूछ रहे हैं।"
            if language == "kn":
                return "ಸರ್, ನಿಮಗೆ ಯಾವ ಸೆನ್ಸರ್ ಮಾಹಿತಿ ಅಥವಾ ಕಮಾಂಡ್ ಬೇಕು ದಯವಿಟ್ಟು ತಿಳಿಸಿ."
            return f"Could you clarify what you'd like to check, {s}? Ask about temperature, humidity, air readings, light, fan, or time."

        if intent == "greeting":
            hour = datetime.now().hour
            sal = "Good morning" if hour < 12 else ("Good afternoon" if hour < 17 else "Good evening")
            if language == "hi":
                return "नमस्ते सर, मैं जार्विस एआई हूँ। आपकी क्या सेवा कर सकता हूँ?"
            if language == "kn":
                return "ನಮಸ್ಕಾರ ಸರ್, ನಾನು ಜಾರ್ವಿಸ್ ಎಐ. ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?"
            return f"{sal}, {s}. JARVIS AI is online and ready."

        if intent == "stop_speaking":
            if language == "hi":
                return "जी सर, मैं अभी रुक जाता हूँ।"
            if language == "kn":
                return "ಸರಿ ಸರ್, ನಾನು ಮಾತನಾಡುವುದನ್ನು ನಿಲ್ಲಿಸುತ್ತೇನೆ."
            return f"Stopping voice output now, {s}."

        if intent == "open_dashboard":
            if language == "hi":
                return "जी सर, मैं स्मार्ट रूम डैशबोर्ड खोल रहा हूँ।"
            if language == "kn":
                return "ಖಂಡಿತ ಸರ್, ಸ್ಮಾರ್ಟ್ ರೂಮ್ ಡ್ಯಾಶ್‌ಬೋರ್ಡ್ ತೆರೆಯುತ್ತಿದ್ದೇನೆ."
            return f"Opening the JARVIS AI SmartRoom dashboard, {s}."

        if intent == "show_history":
            if language == "hi":
                return "जी सर, आज का सेंसर इतिहास चार्ट और तालिका खोली जा रही है।"
            if language == "kn":
                return "ಸರಿ ಸರ್, ಇಂದಿನ ಸೆನ್ಸರ್ ಇತಿಹಾಸವನ್ನು ತೆರೆಯುತ್ತಿದ್ದೇನೆ."
            return f"Displaying today's SQLite sensor history charts, {s}."

        if intent == "export_report":
            if language == "hi":
                return "जी सर, आज की CSV सेंसर रिपोर्ट डाउनलोड की जा रही है।"
            if language == "kn":
                return "ಖಂಡಿತ ಸರ್, ಇಂದಿನ CSV ಸೆನ್ಸರ್ ವರದಿಯನ್ನು ರಫ್ತು ಮಾಡಲಾಗುತ್ತಿದೆ."
            return f"Exporting today's sensor report as CSV, {s}."

        if intent == "light_on":
            if language == "hi":
                return "जी सर, मैंने लाइट चालू कर दी है।"
            if language == "kn":
                return "ಸರಿ ಸರ್, ಲೈಟ್ ಆನ್ ಮಾಡಲಾಗಿದೆ."
            return f"Light turned on, {s}."

        if intent == "light_off":
            if language == "hi":
                return "जी सर, मैंने लाइट बंद कर दी है।"
            if language == "kn":
                return "ಸರಿ ಸರ್, ಲೈಟ್ ಆಫ್ ಮಾಡಲಾಗಿದೆ."
            return f"Light turned off, {s}."

        if intent == "auto_enable":
            if language == "hi":
                return "जी सर, ऑटोमैटिक लाइटिंग मोड चालू कर दिया गया है।"
            if language == "kn":
                return "ಸರಿ ಸರ್, ಸ್ವಯಂಚಾಲಿತ ದೀಪ ನಿಯಂತ್ರಣವನ್ನು ಸಕ್ರಿಯಗೊಳಿಸಲಾಗಿದೆ."
            return f"Automatic PIR lighting mode is now enabled, {s}."

        if intent == "auto_disable":
            if language == "hi":
                return "जी सर, ऑटोमैटिक मोड बंद करके मैनुअल नियंत्रण चालू किया गया है।"
            if language == "kn":
                return "ಸರಿ ಸರ್, ಆಟೋ ಮೋಡ್ ನಿಲ್ಲಿಸಿ ಮ್ಯಾನುಯಲ್ ನಿಯಂತ್ರಣ ಸಕ್ರಿಯಗೊಳಿಸಲಾಗಿದೆ."
            return f"Automatic mode disabled; manual control is active, {s}."

        if intent == "fan_auto_enable":
            return f"Automatic emergency fan control (ON during emergencies or blinking red light) enabled, {s}."

        if intent == "fan_auto_disable":
            return f"Automatic fan control disabled; manual fan priority active, {s}."

        if intent in ("buzzer_on", "buzzer_off", "buzzer_silence", "buzzer_test", "buzzer_beep1", "buzzer_beep4", "buzzer_auto"):
            dev_name = "simulation buzzer" if is_sim else "ESP32 D5 buzzer"
            if not is_sim and not state.get("esp32_connected"):
                return f"Cannot sound the ESP32 D5 buzzer because ESP32 is disconnected, {s}."
            if intent == "buzzer_silence":
                return f"The {dev_name} has been silenced, {s}."
            if intent == "buzzer_off":
                return f"The {dev_name} is turned OFF, {s}."
            if intent == "buzzer_auto":
                return f"Restored automatic alarm mode for the {dev_name}, {s}."
            if intent == "buzzer_beep1":
                return f"Playing a single test beep on the {dev_name}, {s}."
            if intent == "buzzer_beep4":
                return f"Playing four short alert beeps on the {dev_name}, {s}."
            if intent == "buzzer_test":
                return f"Playing three short test beeps on the {dev_name}, {s}."
            return f"The {dev_name} alarm is activated, {s}."

        if intent == "query_light_status":
            light_on = bool(state.get("light_on", False))
            lmode = "AUTO" if state.get("light_auto", True) else "MANUAL"
            return f"The room light on GPIO23 is currently {'ON' if light_on else 'OFF'} ({lmode} mode), {s}."

        if intent == "query_fan_status":
            uno_ok = bool(state.get("uno_connected"))
            locked = bool(state.get("actuator_locked", True))
            if is_sim:
                return f"In simulation mode, the virtual fan is {'ON' if state.get('fan_on') else 'OFF'}, {s}."
            if not uno_ok:
                return f"The COM3 relay UNO is currently offline, {s}. Physical fan rotation cannot be verified."
            if locked:
                return f"The actuator safety lock is engaged, {s}, so the COM3 D7 relay is held OFF."
            cmd_on = bool(state.get("relay_commanded"))
            return (
                f"The COM3 D7 relay is commanded {'ON' if cmd_on else 'OFF'}, {s}. "
                "There is no D2 contact feedback wired, so physical blade rotation is not independently sensed."
            )

        if intent in ("fan_on", "fan_off"):
            desired = intent == "fan_on"
            uno_ok = bool(state.get("uno_connected"))
            locked = bool(state.get("actuator_locked", True))
            if is_sim:
                return f"Virtual fan turned {'on' if desired else 'off'}, {s}."
            if not uno_ok:
                return f"The fan and relay controller remain disabled because the relay UNO is offline, {s}."
            if locked and desired:
                return f"Actuator safety lock is active until final wiring is confirmed, {s}. Fan remains disabled OFF."
            if language == "hi":
                return f"जी सर, COM3 रिले पंखे को {'चालू (ON)' if desired else 'बंद (OFF)'} करने का कमांड भेज दिया गया है (D2 फीडबैक के बिना)।"
            if language == "kn":
                return f"ಸರಿ ಸರ್, COM3 ರಿಲೇ ಫ್ಯಾನ್ ಅನ್ನು {'ಆನ್' if desired else 'ಆಫ್'} ಮಾಡಲು ಕಮಾಂಡ್ ಕಳುಹಿಸಲಾಗಿದೆ (D2 ಫೀಡ್‌ಬ್ಯಾಕ್ ಇಲ್ಲ)."
            return f"Commanded the COM3 relay fan {'ON' if desired else 'OFF'} (no D2 contact feedback wired), {s}."

        if intent == "all_off":
            if language == "hi":
                return "जी सर, कमरे की लाइट बंद कर दी गई है। रिले कंट्रोलर पहले से ऑफ़लाइन है।"
            if language == "kn":
                return "ಸರಿ ಸರ್, ರೂಮ್ ಲೈಟ್ ಆಫ್ ಮಾಡಲಾಗಿದೆ. ರಿಲೇ ಕಂಟ್ರೋಲರ್ ಈಗಾಗಲೇ ಆಫ್‌ಲೈನ್ ಆಗಿದೆ."
            return f"Room light turned off, {s}. The relay controller remains offline."

        if intent == "query_temperature":
            t = state.get("temperature_c")
            if t is None:
                return f"Temperature sensor reading is currently unavailable, {s}."
            sugg = (" " + NovaAssistant.build_room_suggestion(state, language, s)) if detailed else ""
            if language == "hi":
                return f"सर, कमरे का तापमान {t:.1f} डिग्री सेल्सियस है।{sim_tag}{sugg}"
            if language == "kn":
                return f"ಸರ್, ರೂಮಿನ ತಾಪಮಾನ {t:.1f} ಡಿಗ್ರಿ ಸೆಲ್ಸಿಯಸ್ ಆಗಿದೆ.{sim_tag}{sugg}"
            return f"The room temperature is {t:.1f} degrees Celsius, {s}.{sim_tag}{sugg}"

        if intent == "query_humidity":
            h = state.get("humidity_pct")
            if h is None:
                return f"Humidity sensor reading is currently unavailable, {s}."
            if language == "hi":
                return f"सर, कमरे में नमी {h:.1f} प्रतिशत है।{sim_tag}"
            if language == "kn":
                return f"ಸರ್, ರೂಮಿನ ಆರ್ದ್ರತೆ ಶೇಕಡಾ {h:.1f} ಆಗಿದೆ.{sim_tag}"
            return f"The room humidity is {h:.1f} percent, {s}.{sim_tag}"

        if intent == "query_air_quality":
            raw = state.get("gas_raw")
            mv = state.get("mq_mv")
            rel = state.get("gas_relative_pct")
            if raw is None or rel is None:
                return f"Air sensor readings are currently unavailable, {s}."
            mv_part = f" ({int(round(mv))} mV)" if mv is not None else ""
            extra = " No calibrated AQI, CO2 ppm, or health classification is claimed." if detailed else ""
            if language == "hi":
                return f"सर, MQ-135 का अनकैलिब्रेटेड रॉ मान {raw}/4095{mv_part} और सापेक्ष स्तर {rel:.1f}% है। यह प्रमाणित AQI या CO2 नहीं है।{sim_tag}"
            if language == "kn":
                return f"ಸರ್, MQ-135 ಅನ್‌ಕ್ಯಾಲಿಬ್ರೇಟೆಡ್ ರಾ ರೀಡಿಂಗ್ {raw}/4095{mv_part} ಮತ್ತು ಸಾಪೇಕ್ಷ ಮಟ್ಟ {rel:.1f}% ಇದೆ. ಇದು ಪ್ರಮಾಣೀಕೃತ AQI ಅಲ್ಲ.{sim_tag}"
            return (
                f"Uncalibrated MQ-135 reading is {raw} of 4095{mv_part} ({rel:.1f}% relative), {s}. "
                f"It is not a calibrated AQI or ppm reading.{extra}{sim_tag}"
            )

        if intent == "query_motion":
            m = bool(state.get("motion_detected", False))
            pir_ready = bool(state.get("pir_ready", True))
            if not pir_ready and not is_sim:
                rem = state.get("warmup_rem_s", 0)
                return f"PIR motion sensor is still stabilizing ({rem} seconds remaining), {s}."
            if language == "kn":
                return "ಹೌದು ಸರ್, PIR ಸೆನ್ಸರ್‌ನಲ್ಲಿ ಚಲನೆ ಕಂಡುಬಂದಿದೆ." if m else "ಇಲ್ಲ ಸರ್, ಸದ್ಯಕ್ಕೆ PIR ಸೆನ್ಸರ್‌ನಲ್ಲಿ ಯಾವುದೇ ಚಲನೆ ಪತ್ತೆಯಾಗಿಲ್ಲ."
            if language == "hi":
                return "हाँ सर, PIR सेंसर में गतिविधि का पता चला है।" if m else "नहीं सर, अभी कमरे में कोई गतिविधि नहीं मिली है।"
            return (
                f"Yes, {s}, PIR motion detection is active."
                if m
                else f"No motion is currently detected by the PIR sensor, {s}."
            )

        if intent == "query_status":
            t = state.get("temperature_c")
            h = state.get("humidity_pct")
            raw = state.get("gas_raw")
            mot = "detected" if state.get("motion_detected") else "clear"
            light = "ON" if state.get("light_on") else "OFF"
            lmode = "AUTO" if state.get("light_auto", True) else "MANUAL"
            fan_cmd = "ON" if state.get("relay_commanded") else "OFF"
            if is_sim:
                relay_lbl = f"SIM {fan_cmd}"
            elif not state.get("uno_connected"):
                relay_lbl = "OFFLINE"
            elif state.get("actuator_locked", True):
                relay_lbl = "LOCKED SAFE OFF"
            else:
                relay_lbl = f"COMMANDED {fan_cmd} (No D2 Feedback)"
            t_str = f"{t:.1f}°C" if t is not None else "unavailable"
            h_str = f"{h:.1f}%" if h is not None else "unavailable"
            g_str = f"{raw}/4095 uncalibrated" if raw is not None else "unavailable"
            sugg = NovaAssistant.build_room_suggestion(state, language, s)
            sugg_pad = f" {sugg}" if sugg else ""
            if language == "hi":
                return f"सर, कमरा स्थिति: तापमान {t_str}, नमी {h_str}, MQ-135 {g_str}, PIR गतिविधि {mot}, लाइट {light} ({lmode}), रिले {relay_lbl}.{sugg_pad}{sim_tag}"
            if language == "kn":
                return f"ಸರ್, ರೂಮ್ ಸ್ಥಿತಿ: ತಾಪಮಾನ {t_str}, ಆರ್ದ್ರತೆ {h_str}, MQ-135 {g_str}, PIR ಚಲನೆ {mot}, ಲೈಟ್ {light} ({lmode}), ರಿಲೇ {relay_lbl}.{sugg_pad}{sim_tag}"
            return (
                f"Room status report, {s}: Temperature {t_str}, Humidity {h_str}, "
                f"MQ-135 {g_str}, PIR motion detection {mot}, Light {light} ({lmode}), "
                f"and Relay controller {relay_lbl}.{sugg_pad}{sim_tag}"
            )

        return ""

    async def ask_general_ai_detailed(
        self,
        prompt: str,
        room_summary: str,
        language: str = "en",
        ai_mode: str = "hybrid",
        preferred_provider: str | None = None,
        fallback_enabled: bool = True,
        allow_paid_fallback: bool = False,
        address_as: str = "Sir",
        recent_turns: list[dict[str, Any]] | None = None,
        memory_context: str = "",
        detailed: bool = False,
    ) -> AIResult:
        """
        Answer conversational, coding, or educational questions via Hybrid AIEngine
        with fallback, usage tracking, and zero shell/GPIO capability.
        """
        pref = preferred_provider or self.settings.ai_preferred_provider or "gemini"
        return await self.ai_engine.generate_chat(
            prompt=prompt,
            room_summary=room_summary,
            language=language,
            ai_mode=ai_mode,
            preferred_provider=pref,
            fallback_enabled=fallback_enabled,
            allow_paid_fallback=allow_paid_fallback,
            address_as=address_as,
            recent_turns=recent_turns,
            memory_context=memory_context,
            detailed=detailed,
        )

    async def ask_general_ai(
        self,
        prompt: str,
        room_summary: str,
        language: str = "en",
        ai_mode: str = "hybrid",
        address_as: str = "Sir",
        recent_turns: list[dict[str, Any]] | None = None,
        memory_context: str = "",
        detailed: bool = False,
    ) -> str:
        res = await self.ask_general_ai_detailed(
            prompt=prompt,
            room_summary=room_summary,
            language=language,
            ai_mode=ai_mode,
            address_as=address_as,
            recent_turns=recent_turns,
            memory_context=memory_context,
            detailed=detailed,
        )
        return res.text

    def stream_general_ai(
        self,
        prompt: str,
        room_summary: str,
        language: str = "en",
        ai_mode: str = "hybrid",
        preferred_provider: str | None = None,
        fallback_enabled: bool = True,
        allow_paid_fallback: bool = False,
        address_as: str = "Sir",
        recent_turns: list[dict[str, Any]] | None = None,
        memory_context: str = "",
        detailed: bool = False,
    ):
        pref = preferred_provider or self.settings.ai_preferred_provider or "gemini"
        return self.ai_engine.stream_chat(
            prompt=prompt,
            room_summary=room_summary,
            language=language,
            ai_mode=ai_mode,
            preferred_provider=pref,
            fallback_enabled=fallback_enabled,
            allow_paid_fallback=allow_paid_fallback,
            address_as=address_as,
            recent_turns=recent_turns,
            memory_context=memory_context,
            detailed=detailed,
        )

    async def ask_optional_online_ai(self, prompt: str, room_summary: str) -> str:
        return await self.ask_general_ai(prompt, room_summary)


JarvisAssistant = NovaAssistant
