# Local AI & Speech Models Evaluation Report

Measured directly on this Windows 11 laptop (`RAM_TOTAL_MB=15987.3`, `RAM_AVAIL_MB=3868.5` at test time, CPU-only inference).

## 1. Speech-to-Text (Vosk) Comparison

| Model | License | Observed Load Time | Observed RSS Memory Delta | Notes |
|---|---|---|---|---|
| `vosk-model-small-en-in-0.4` | Apache-2.0 | **507.1 ms** | **+84.7 MB** | Primary English model — optimized for Indian English accents |
| `vosk-model-small-en-us-0.15` | Apache-2.0 | **701.6 ms** | **+32.4 MB** | Secondary US English fallback |
| `vosk-model-small-hi-0.22` | Apache-2.0 | Installed | Lightweight | Offline Hindi command recognition |

*Memory optimization:* `OfflineSTT` caches at most **one** loaded Vosk model in memory at a time and releases the previous model before loading another language.

## 2. Wake-Word Engine (`dscripka/openWakeWord`)

- Code License: **Apache-2.0**; Pretrained `hey_jarvis_v0.1.onnx` weights: **CC-BY-NC-SA 4.0**
- Engine: `onnxruntime==1.32.0` (`openwakeword==0.6.0`)
- Observed Load Time: **151.4 ms** (total process RSS with model active: **182.4 MB**)
- Purpose: Always-local standby `"Hey Jarvis"` detection without recording or uploading audio.

## 3. Intent Engine (`OHF-Voice/hassil`)

- License: **Apache-2.0** (`hassil==3.13.1`)
- Runs strictly deterministic Priority 1–4 slot & phrase matching offline in `<5 ms` before any LLM call.

## 4. Local LLM (Ollama `0.40.22`, MIT License)

| Model | Disk Size | Observed Cold Generate (`keep_alive=0`) | Role |
|---|---|---|---|
| `llama3.2:1b` | ~1.3 GB | **20,236.7 ms** (cold disk load + gen) | Compact default (`OLLAMA_MODEL=llama3.2:1b`), lowest steady-state RAM |
| `qwen2.5:3b` | 1.9 GB | **6,245.8 ms** | Higher-reasoning local option |

*Design Rule:* Priority 1–4 commands (emergency, sensors, fan/light/buzzer/OLED, laptop stats, memory) bypass Ollama completely and finish well below `500 ms` even if Ollama is stopped or unloaded.
