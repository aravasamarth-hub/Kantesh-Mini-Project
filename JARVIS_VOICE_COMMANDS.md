# JARVIS AI — Voice & Text Commands Reference

Wake phrases: **"Hey Jarvis"**, **"Hello Jarvis"**, **"Jarvis"**, **"Activate Jarvis"**  
Active window: **10 minutes (600 s)** per wake activation (`"Stay active"` extends 600 s; `"Go to sleep"` enters standby).

## Priority 1 — Emergency & Voice Interruptions
- `"Acknowledge the emergency"` / `"Clear emergency"`
- `"Jarvis, silence the alarm"` / `"Turn off the buzzer"`
- `"Stop speaking"` / `"Jarvis go to sleep"`

## Priority 2 — Hardware & Safety Controls
- **Negation Guard (Safe Block):** `"Do not turn on the fan"`, `"Never turn on the light"`, `"Don't activate the buzzer"` -> explicitly blocked without touching GPIO/relays.
- **Fan:** `"Turn on the fan"`, `"Turn off the fan"`, `"Enable automatic fan"`, `"Disable automatic fan"`, `"Turn on the fan for five minutes"`
- **Lighting:** `"Turn on the light"`, `"Turn off the light"`, `"Enable automatic lighting"`, `"Turn on both light and fan"`, `"Turn off everything"`
- **Buzzer:** `"Turn on the buzzer"`, `"Test the buzzer"` (Laptop speaker + ESP32 D5 3 short beeps)
- **OLED Display:** `"Turn off OLED display"`, `"Turn on OLED display"`, `"Next OLED page"`, `"Show environment on OLED"`, `"Show motion on OLED"`, `"Show air on OLED"`
- **Tri-Color LEDs:** `"Test green LED"`, `"Test yellow LED"`, `"Test red LED"`, `"Set green LED"`

## Priority 3 — Sensors, Diagnostics & Telegram Reports
- `"What is the room temperature?"` / `"What is the humidity?"`
- `"Check air quality"` / `"Check MQ-135 sensor"` / `"Check MQ-2 smoke sensor"`
- `"Is anyone in the room?"` / `"When was last motion?"`
- `"Is ESP32 connected?"` / `"Check Arduino relay status"`
- `"Give me the complete room status"` / `"Show active alerts"`
- `"Send room report to my phone"` (triggers immediate Telegram report or queues offline)
- `"Show sensor history"` / `"Export today's report"`

## Priority 4 — Personal Assistant, Laptop Telemetry & SQLite Memory
- **System Telemetry (`psutil`):** `"What is my battery level?"`, `"Check CPU usage"`, `"What is my RAM usage?"`, `"Check internet connection"`
- **Apps & Utilities:** `"Open Chrome"`, `"Open Calculator"`, `"Open Notepad"`, `"Open File Explorer"`, `"Open Arduino IDE"`, `"Open VS Code"`, `"Open project folder"`, `"Open dashboard"`
- **Media & Search (Localhost Only):** `"Search Google for ..."`, `"Search YouTube for ..."`, `"Play music"`, `"Increase volume"`, `"Decrease volume"`, `"Mute audio"`
- **Timers & Reminders:** `"Set a timer for 5 minutes"`, `"Remind me to check fan filter in 10 minutes"`, `"Read the latest report"`
- **Memory:** `"Remember my preferred temperature is 26 degrees"`, `"What do you remember about me?"`, `"Forget my preferred temperature"`, `"Clear my conversation history"`

## Priority 5 — General AI Conversation (English, Kannada, Hindi)
- Routed automatically only after Priority 1–4 intents do not match.
- Respects `AI_MODE` (`hybrid`, `auto`, `online`, `offline`) using Ollama (`llama3.2:1b` / `qwen2.5:3b`) or configured free-tier APIs.
