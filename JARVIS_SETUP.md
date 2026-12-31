# JARVIS AI — Setup & Installation Guide

**Project:** Multi-Location IoT Air Quality Monitoring Network & Local JARVIS AI Assistant  
**Location:** `D:\kantesh mini project\SmartRoom-AI`  
**Target OS:** Windows 11 (Intel Core i5, 8–16 GB RAM, CPU inference, zero paid subscriptions required)

---

## 1. Python Environment & Dependencies

All required dependencies live inside the isolated `.venv` virtual environment:

- **Core Web & Hardware:** `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `httpx`, `websockets`, `pyserial`
- **Voice & Wake Word:** `openwakeword==0.6.0`, `onnxruntime==1.32.0`, `vosk==0.3.45`, `hassil==3.13.1`, `sounddevice`, `pyttsx3`, `edge-tts`
- **System Telemetry:** `psutil==7.2.2`, `pystray`, `pillow`

Install or repair anytime with:
```powershell
uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt
```

## 2. Offline Speech & Wake Models

Stored locally inside `models/` (never committed to Git):

| Component | Path / Tag | Purpose |
|---|---|---|
| Indian English STT | `models/vosk-model-small-en-in-0.4` | Primary offline English STT tuned for Indian English |
| US English STT | `models/vosk-model-small-en-us-0.15` | Secondary offline English STT fallback |
| Hindi STT | `models/vosk-model-small-hi-0.22` | Offline Hindi voice command STT |
| Wake Word | `openwakeword` `hey_jarvis_v0.1.onnx` | Offline `"Hey Jarvis"` wake-word detection |
| Local LLM | Ollama `llama3.2:1b` & `qwen2.5:3b` | Local conversational fallback (CPU, `$0`) |

## 3. Running & Managing JARVIS

Use the Windows launcher batch files in the project root:

- `START_JARVIS.bat` — Starts FastAPI backend on port `8000` (prevents duplicates), starts `voice_assistant/run_voice.py`, and opens `http://127.0.0.1:8000`
- `STOP_JARVIS.bat` — Gracefully stops backend + tray assistant processes
- `RESTART_JARVIS.bat` — Clean stop + start
- `CHECK_JARVIS_STATUS.bat` — Verifies backend HTTP `8000`, Ollama `11434`, and masked Telegram status
- `TEST_TELEGRAM.bat` — Sends a verified Telegram test notification
- `scripts/configure_startup.ps1 -Enable` / `-Disable` — Opt-in reversible Windows login Task Scheduler entry

## 4. Environment Configuration (`.env`)

Copy `.env.example` to `.env`. Never commit `.env`. Credentials (`.env`, API keys, Telegram tokens) are automatically masked in API responses and redacted from logs.
