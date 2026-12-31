# Local AI & Selected GitHub Repository Configuration

## Approved Repository Evaluation Summary

| GitHub Repository | Licence | Decision | Measured Performance / Notes |
|---|---|---|---|
| `dscripka/openWakeWord` | Apache-2.0 (`hey_jarvis` CC-BY-NC-SA 4.0) | **INTEGRATED** (`0.6.0` + `onnxruntime`) | Loads in `151.4 ms`; `182.4 MB` RSS process total; zero audio cloud uploads |
| `alphacep/vosk-api` | Apache-2.0 | **INTEGRATED** (`vosk==0.3.45`) | `en-in-0.4`: `507.1 ms` load / `+84.7 MB` RSS; `en-us-0.15`: `701.6 ms` / `+32.4 MB` |
| `OHF-Voice/hassil` | Apache-2.0 | **INTEGRATED** (`hassil==3.13.1`) | Sub-5 ms deterministic offline grammar + negation guard |
| `ollama/ollama` | MIT | **INTEGRATED** (`v0.40.22`) | `llama3.2:1b` (`20,236.7 ms` cold load+gen); `qwen2.5:3b` (`6,245.8 ms`) |
| `nateshmbhat/pyttsx3` | MPL-2.0 | **INTEGRATED** (`2.98`) | Offline Windows SAPI5 male/female voices + 700 ms echo guard |
| `python-telegram-bot/python-telegram-bot` | LGPLv3 | **INTEGRATED** (`22.8` + `JobQueue`) | Async/JobQueue + SQLite offline queue + anti-duplicate IST scheduler |
| `pyserial/pyserial` | BSD-3-Clause | **INTEGRATED** (`3.5+`) | Exclusive VID/PID lock (`10C4:EA60` ESP32 / `1A86:7523` UNO) |
| `KoljaB/RealtimeSTT` | MIT | **SKIPPED (Optional)** | Requires PyTorch + CTranslate2 (`500 MB–2 GB` RAM overhead + OpenMP CPU contention vs Vosk's `+84.7 MB`) |
| `Akash-R-tech/JARVIS` | Reference Only | **PATTERN REFERENCE** | Evaluated modular separation without executing external scripts |
