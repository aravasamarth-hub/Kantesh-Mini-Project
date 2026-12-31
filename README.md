# Kantesh Mini Project — JARVIS AI SmartRoom

An offline-first smart-room automation, multi-location IoT air quality monitoring network, desktop automation toolset, and multilingual voice assistant (**JARVIS AI**) built with **ESP32 DevKit V1**, **Arduino UNO CH340**, **Python FastAPI**, **SQLite**, and a responsive **Glassmorphism PWA** dashboard.

> **Safety & Scientific Integrity Notice:**
>
> - **NEVER** connect 230V AC household mains electricity to this prototype.
> - **MQ-135** and **MQ-2** provide **uncalibrated raw ADC and millivolt readings** with relative alert tracking — never fabricated calibrated AQI or ppm values.
> - `ACTUATORS_VERIFIED` remains `false` in [config.h](firmware/main/smartroom_esp32/config.h) and relay activation stays protected behind safety locks (`RELAY_DRY_TEST_ONLY=true`, `ALLOW_RELAY_ACTIVATION=false`) until physical wiring is confirmed.
> - Arduino UNO `D7` relay (`RELAY_ACTIVE_LOW = false`) has **no `D2` contact feedback**; the dashboard accurately reports commanded fan state.

## 1. Quick Start on Any Windows Laptop (No Hardware Required)

```powershell
git clone https://github.com/aravasamarth-hub/Kantesh-Mini-Project.git
cd Kantesh-Mini-Project
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Edit `.env` (`SMARTROOM_MODE=simulation` is the default), set your local login credentials (`SMARTROOM_ADMIN_USERNAME` and `SMARTROOM_ADMIN_PASSWORD`), and launch:

```powershell
.\.venv\Scripts\python.exe scripts\jarvis_proc.py start --sim --open
```

- **Dashboard & Voice UI:** `http://127.0.0.1:8000`
- **Same-Wi-Fi Mobile View:** `http://<YOUR-LAN-IP>:8000` *(localhost-only endpoints such as AI keys and desktop automation block LAN clients with HTTP `403`)*
- **Stop / Restart / Status:** Use `STOP_JARVIS.bat`, `RESTART_JARVIS.bat`, or `CHECK_JARVIS_STATUS.bat`.

## 2. Project Structure

```text
Kantesh-Mini-Project/
  backend/               # FastAPI REST + SSE + WebSocket API, SQLite DB, SerialBridge, Automation
  voice_assistant/       # JARVIS AI (openWakeWord, Vosk STT, Piper/Edge/SAPI5 TTS, Hybrid AI Engine, Telegram)
  frontend/              # Glassmorphism PWA dashboard, dynamic room controls, 5-viewport responsive UI
  firmware/              # ESP32 & Arduino UNO sketches (16_jarvis_v2_triled_mq2_oled.ino, 14_uno_combined_controller.ino)
  hardware/              # Pin mapping, wiring safety guides & circuit diagrams
  docs/                  # Voice commands reference (VOICE_COMMANDS.md) & evaluations
  scripts/               # setup.ps1, jarvis_proc.py, setup_telegram.py, start/flash scripts
  tests/                 # Full automated pytest suite (99 tests)
```

## 3. Verified Hardware Pin Mapping

| Controller | Component | Pin / Interface |
| --- | --- | --- |
| ESP32 DevKit V1 (`COM4`) | DHT22 Temperature & Humidity | `GPIO4` |
| ESP32 DevKit V1 (`COM4`) | HC-SR501 PIR Motion (`INPUT_PULLDOWN`) | `GPIO27` |
| ESP32 DevKit V1 (`COM4`) | OLED SSD1306 (`128x64`, `0x3C`, `100 kHz`) | `SDA=GPIO21`, `SCL=GPIO22` |
| ESP32 DevKit V1 (`COM4`) | MQ-135 (via 10k/10k divider) | `GPIO32` |
| ESP32 DevKit V1 (`COM4`) | MQ-2 (via 10k/10k divider) | `GPIO35` |
| ESP32 DevKit V1 (`COM4`) | Green / Yellow (Room Light) / Red LEDs | `GPIO18` / `GPIO23` / `GPIO19` |
| ESP32 DevKit V1 (`COM4`) | Active D5 Buzzer (`15s` max timeout) | `GPIO5` (`D5`) |
| Arduino UNO CH340 (`COM3`/`COM6`) | 12V Fan Cooling Relay (`RELAY_ACTIVE_LOW = false`) | `D7` |

See [HARDWARE_CONNECTIONS.md](HARDWARE_CONNECTIONS.md), [wiring_guide.md](hardware/wiring_guide.md), and [FRIEND_SETUP_GUIDE.md](FRIEND_SETUP_GUIDE.md) for wiring and flashing steps.

## 4. Local AI, Voice & Telegram Setup

- **Offline AI (Ollama):** Install Ollama and pull `ollama pull llama3.2:1b` (fast default) and optionally `ollama pull qwen2.5:3b` (reasoning).
- **Online AI (Optional):** Add free-tier keys (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`) only inside your local `.env` or via the localhost dashboard UI.
- **Offline Speech Models:** Place Vosk (`vosk-model-small-en-in-0.4`, `vosk-model-small-en-us-0.15`, `vosk-model-small-hi-0.22`) and Piper (`en_US-ryan-low.onnx`, `en_US-amy-low.onnx`) inside `models/` (see [JARVIS_INSTALLATION.md](JARVIS_INSTALLATION.md) and [FRIEND_SETUP_GUIDE.md](FRIEND_SETUP_GUIDE.md)).
- **Telegram Alerts:** Create a bot with `@BotFather` and run `.\.venv\Scripts\python.exe scripts\setup_telegram.py`.
- **Voice Command Reference:** See [docs/VOICE_COMMANDS.md](docs/VOICE_COMMANDS.md).

## 5. Automated Verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node --check frontend\js\app.js
```
