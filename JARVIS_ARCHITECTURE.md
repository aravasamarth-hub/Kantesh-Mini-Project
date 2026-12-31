# JARVIS AI — System Architecture

## 1. High-Level Overview

JARVIS AI operates as an **offline-first, hardware-independent** local assistant backed by FastAPI + SQLite + local audio/wake pipelines, optionally coupled to ESP32 (`COM4`) and Arduino UNO (`COM3`) hardware bridges and Telegram smartphone notifications.

```text
Microphone / UI Input
        │
        ▼
[OpenWakeWord ("Hey Jarvis") + Single Mic Lock + Echo Guard]
        │
        ▼
[Hassil + Negation Guard + Priority 1–5 Intent Router] (< 50 ms)
   ├── P1: Emergency Ack / Buzzer Silence / Stop Speaking
   ├── P2: Deterministic Hardware (Fan / Light / Buzzer / Tri-LED / OLED)
   ├── P3: Real Telemetry / SQLite History / Telegram Report
   ├── P4: Laptop Tools (psutil CPU/RAM/Battery, Apps, Timers, Memory)
   └── P5: Hybrid LLM (Ollama llama3.2:1b / qwen2.5:3b / Free Cloud API)
```

## 2. Core Modules (`voice_assistant/` & `backend/`)

| Module | Responsibility |
|---|---|
| `voice_assistant/intent_engine.py` | `hassil` grammar matching, negation blocking (`"do not turn on..."`), Priority 1–5 classification |
| `voice_assistant/command_parser.py` | Multilingual intent parser (EN / HI / KN), timed duration parsing |
| `voice_assistant/wake_word.py` | Single-lock mic capture + `OpenWakeWordDetector` (`hey_jarvis_v0.1.onnx`) + RMS/VAD |
| `voice_assistant/speech_recognition.py` | Single-model-at-a-time Vosk STT (`en-in`, `en-us`, `hi`) |
| `voice_assistant/speech_output.py` | Windows SAPI5 offline TTS + optional Edge TTS + 700 ms echo cooldown |
| `voice_assistant/hardware_tools.py` | Deterministic hardware/OLED/Tri-LED/sensor command execution |
| `voice_assistant/laptop_tools.py` | Allowlisted Windows apps, `psutil` battery/CPU/RAM/internet, SQLite timers & reminders |
| `voice_assistant/memory.py` | Persistent SQLite personal memory with secret rejection (`password`, `api_key`, `token`) |
| `voice_assistant/report_generator.py` | Aligned 5-minute IST statistics & formatted SmartRoom report builder |
| `voice_assistant/notification_service.py` | Telegram Bot API sender, offline queue, reconnect single-summary flush |
| `voice_assistant/emergency_manager.py` | Critical temp/gas trigger, 60 s cooldown repeat guard, single recovery notice |
| `backend/services/serial_bridge.py` | VID/PID verified CP210x ESP32 (`COM4`) & CH340/FTDI UNO (`COM3`) bridge |
| `backend/services/room_controller.py` | Mode separation (`hardware` vs `simulation`), safety locks, 5-min IST scheduler |
| `backend/automation/engine.py` | Temp `30°C/28°C` hysteresis, PIR 30s timeout, MQ-2 anti-spark lock, Tri-LED state logic |
| `backend/database/db.py` | SQLite WAL schema (`sensor_readings`, `alerts`, `notification_logs`, `notification_queue`, `notification_state`, `reminders`, `location_nodes`) |

## 3. Verified Hardware Pin Map & Safety Notes

- **ESP32 DevKit V1 (`COM4`, CP210x):**
  - `GPIO4`: DHT22 Temperature & Humidity
  - `GPIO27`: HC-SR501 PIR (`INPUT_PULLDOWN`, 60 s warmup)
  - `GPIO21 / GPIO22`: SSD1306 128x64 OLED (`0x3C`, `100 kHz`)
  - `GPIO32`: MQ-135 Analog (`10k+10k` divider, uncalibrated ADC/mV only)
  - `GPIO5` (`D5_BEEP3`): Verified active HYDZ 5V buzzer 3-beep pulse (`GPIO25` kept locked `LOW`)
  - `GPIO23`: Room LED (`220 ohm`), expandable to Tri-Color Indicator LEDs (`GPIO18` Green, `GPIO23` Yellow, `GPIO19` Red) in `16_jarvis_v2_triled_mq2_oled.ino`
  - **CRITICAL `GPIO34` ADC Hardware Finding:** On this specific ESP32 unit (`10b_adc_pin_check.ino`), `GPIO34` read `165.2 mV` average on a `1657 mV` test divider. Therefore `16_jarvis_v2_triled_mq2_oled.ino` assigns optional `MQ-2` to **`GPIO35`** (`MQ2_ENABLED false` until wired) instead of faulty `GPIO34`.
- **Arduino UNO (`COM3`, CH340):**
  - `D7`: Relay control (`10 s` watchdog, `30°C ON / 28°C OFF`, no `D2` feedback — reports `COMMANDED_ONLY`).
  - `ALLOW_RELAY_ACTIVATION=false` by default until final 12 V wiring is confirmed.

## 4. Hardware-Independent Behavior

If ESP32, UNO, and internet are all disconnected, JARVIS starts without waiting, handles voice/text commands locally, provides laptop tools/memory/time, shows `HW OFFLINE` honestly, clears pending unexecuted device actions, and never falls back to fake simulated readings.
