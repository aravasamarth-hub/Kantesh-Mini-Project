# Phase 26 Performance & Local AI Benchmark Report

**Host System:** Windows 11 laptop (`~15.6 GB` total RAM, CPU-only inference, no discrete GPU required)  
**Measurement Rule:** Parser/command latency, LLM inference, and end-to-end TTS audio generation latency are reported separately (never disguised as full human voice latency).

---

## 1. End-to-End Request + Audio Synthesis Latency (All 11 Phase 25 Commands)

Measured against the live FastAPI server (`http://127.0.0.1:8000`) including `/api/voice/command` + `/api/voice/tts` audio byte synthesis (`Online Edge Neural` or automatic `Offline Piper WAV` fallback):

| Spoken Command | Route / Model | Command Latency (ms) | TTS Audio Synth (ms) | TTS Engine Used | Total E2E (ms) |
|---|---|---:|---:|---|---:|
| `"Hey Jarvis."` | `wake_activate` (`allowlist`) | 28.7 | 5,281.5 | `edge-neural-online` | 5,310.3 |
| `"How are you?"` | `general_chat` (`llama3.2:1b` cold) | 8,178.6 | 10,139.9 | `piper-offline` | 18,318.5 |
| `"What is the time?"` | `tell_time_date` (`allowlist`) | 306.5 | 8,731.9 | `piper-offline` | 9,038.5 |
| `"Introduce yourself."` | `general_chat` (`llama3.2:1b` warm) | 642.3 | 8,929.3 | `piper-offline` | 9,571.6 |
| `"Explain artificial intelligence."` | `general_chat` (`llama3.2:1b`) | 3,669.6 | *19.7 (`422` fixed post-run)* | *(fixed → `200 OK`, `5.08 MB` WAV)* | 3,689.3 |
| `"What is my battery percentage?"` | `laptop_battery` (`allowlist`) | 74.0 | 8,750.6 | `piper-offline` | 8,824.6 |
| `"Open Calculator."` | `laptop_open_calculator` | 80.3 | 4,878.9 | `edge-neural-online` | 4,959.2 |
| `"Check room temperature."` | `query_temperature` | 28.3 | 1,223.6 | `edge-neural-online` | 1,251.9 |
| `"Switch to female voice."` | `voice_set_female` | 60.8 | 2,425.9 | `edge-neural-online` | 2,486.7 |
| `"Switch to male voice."` | `voice_set_male` | 60.1 | 8,675.5 | `piper-offline` | 8,735.7 |
| `"Stop speaking."` | `stop_speaking` | 28.4 | 0.0 | `none` | 28.4 |

- **Known Command Command-Only Latency (`8` commands):** **`28.3 – 306.5 ms`** (all **below 500 ms** target; `6/8` below `100 ms`).
- **E2E Command + Audio Synthesis (`11` commands, before tightening Edge timeout to `4.0 s`):** **`P50 = 5,310.3 ms`**, **`P95 = 18,318.5 ms`**, **`min = 28.4 ms`**, **`max = 18,318.5 ms`**.  
  *(Optimization landed afterward lowered online Edge wait cap from `8.5 s` → `4.0 s` so fallback to offline Piper never stalls `8.5 s`.)*

---

## 2. Ollama Accuracy & Speed Comparison (`llama3.2:1b` vs `qwen2.5:3b`)

Identical prompts evaluated directly against local `http://127.0.0.1:11434/api/chat` (`num_predict=80`, `temperature=0.2`):

| Task | `llama3.2:1b` Latency (ms) | `llama3.2:1b` Speed | `llama3.2:1b` Accuracy | `qwen2.5:3b` Latency (ms) | `qwen2.5:3b` Speed | `qwen2.5:3b` Accuracy |
|---|---:|---:|---|---:|---:|---|
| Hysteresis Explanation (`qa`) | 9,128.7 | 98.2 tok/s | **FAIL** (incorrect fan speed claim) | 6,492.5 | 70.2 tok/s | **PASS** (accurate threshold gap) |
| Hysteresis Math (`30°C - 2°C`) | 220.6 | 99.3 tok/s | **FAIL** ("can't provide info") | 329.2 | 71.6 tok/s | **PASS** ("turns OFF at 28°C") |
| Structured JSON Tool Plan | 357.2 | 104.1 tok/s | **PASS** | 431.9 | 74.4 tok/s | **PASS** |
| **Overall Accuracy** | — | — | **1 / 3 (33%)** | — | — | **3 / 3 (100%)** |

- **Selected Strategy:** `llama3.2:1b` stays as lightweight fast default / low-RAM fallback, while `AIEngine._select_ollama_model()` routes explanations, math, and structured task interpretation to **`qwen2.5:3b`** whenever installed and available RAM $\ge$ `1.8 GB`.
