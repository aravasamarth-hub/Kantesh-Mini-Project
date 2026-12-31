# JARVIS AI — Performance Benchmark Report

Measured directly on `D:\kantesh mini project\SmartRoom-AI` (Windows 11 laptop, `15,987.3 MB` total RAM, `3,868.5 MB` available before loading models, CPU-only inference).

## 1. Local AI & Speech Model Footprints

| Component | Cold Load Time | Memory Footprint / Metric | Notes |
|---|---|---|---|
| `vosk-model-small-en-in-0.4` | **507.1 ms** | **+84.7 MB** RSS delta | Loaded lazily one language at a time |
| `vosk-model-small-en-us-0.15` | **701.6 ms** | **+32.4 MB** RSS delta | Secondary fallback |
| `openwakeword` (`hey_jarvis_v0.1.onnx`) | **151.4 ms** | **182.4 MB** total process RSS | Runs local ONNX inference (`onnxruntime==1.32.0`) |
| Ollama `llama3.2:1b` | **20,236.7 ms** (cold disk load + gen, `keep_alive=0`) | Compact 1B local fallback | Bypassed completely by Priority 1–4 commands |
| Ollama `qwen2.5:3b` | **6,245.8 ms** (cold gen, `keep_alive=0`) | 1.9 GB local option | General AI fallback when selected |

## 2. Priority 1–4 Local Command End-to-End API Latencies

Measured via `FastAPI TestClient` hitting `POST /api/voice/command` with Ollama offline (`127.0.0.1:19999`), including HTTP parsing, `hassil` / intent matching, SQLite logging, and response formatting (`LATENCY_SUMMARY: count=10, min=32.17 ms, median=49.82 ms, max=184.45 ms`):

| Command | Routed Intent | Observed End-to-End Time |
|---|---|---|
| `"Hey Jarvis, turn on the light"` | `light_on` | **95.40 ms** |
| `"Turn off the light"` | `light_off` | **44.17 ms** |
| `"What is the room temperature?"` | `query_temperature` | **44.94 ms** |
| `"Check humidity"` | `query_humidity` | **32.17 ms** |
| `"Check air quality"` | `query_air_quality` | **47.53 ms** |
| `"What is my CPU usage?"` | `laptop_cpu` | **184.45 ms** *(includes `150 ms` `psutil.cpu_percent` sampling interval)* |
| `"What is my RAM usage?"` | `laptop_ram` | **52.10 ms** |
| `"Remember my preferred temp is 26 degrees"` | `memory_remember` | **96.98 ms** |
| `"What do you remember about me?"` | `memory_recall` | **131.86 ms** |
| `"Do not turn on the fan"` | `negated_blocked` | **32.39 ms** |

All tested Priority 1–4 local commands finish **3x–15x faster** than the `< 500 ms` target (`32–184 ms`), down from the previous ~12-second LLM-bound worst case.
