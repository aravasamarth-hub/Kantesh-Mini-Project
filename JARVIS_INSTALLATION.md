# JARVIS AI — Installation Guide

**Project:** Multi-Location IoT Air Quality Monitoring Network (`D:\kantesh mini project\SmartRoom-AI`)

## 1. Python Virtual Environment & Packages
All packages run cleanly inside `.venv` (`uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt`):
- `fastapi`, `uvicorn[standard]`, `pydantic-settings`, `httpx==0.28.1`, `pyserial`
- `openwakeword==0.6.0`, `onnxruntime==1.32.0`, `vosk==0.3.45`, `hassil==3.13.1`, `sounddevice`
- `pyttsx3==2.98` (Windows SAPI5), `edge-tts`, `psutil==7.2.2`, `python-telegram-bot==22.8` (`[job-queue]`, `apscheduler==3.11.4`), `pystray`, `pillow`, `pytest`

## 2. Offline Speech & Wake Models (`models/`)
- Indian English STT: `models/vosk-model-small-en-in-0.4` (`507.1 ms` load, `+84.7 MB` RSS delta)
- US English STT fallback: `models/vosk-model-small-en-us-0.15` (`701.6 ms` load, `+32.4 MB` RSS delta)
- Hindi STT: `models/vosk-model-small-hi-0.22`
- Wake Word: `openwakeword` `hey_jarvis_v0.1.onnx` (`151.4 ms` load, `182.4 MB` RSS total with runtime)
- Local LLM: Ollama `0.40.22` with `llama3.2:1b` (default light fallback) and `qwen2.5:3b`

## 3. Startup & Lifecycle Scripts
- `START_JARVIS.bat` — Single-instance launcher (`http://127.0.0.1:8000`) + desktop voice tray
- `STOP_JARVIS.bat` — Cleanly stops port `8000` backend & tray voice process without touching unrelated apps
- `RESTART_JARVIS.bat` — Full stop + start
- `CHECK_JARVIS_STATUS.bat` — Verifies backend HTTP `8000`, Ollama `11434`, and masked Telegram configuration
- `TEST_TELEGRAM.bat` — Sends a test Telegram notification
- `ENABLE_AUTOSTART.bat` / `DISABLE_AUTOSTART.bat` — Visible, reversible Windows Task Scheduler login autostart (`JARVIS_AI_SmartRoom`)
