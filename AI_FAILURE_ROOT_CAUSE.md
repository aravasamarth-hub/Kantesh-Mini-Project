# AI Failure Root Cause Analysis (Phase 25–26)

**Project:** `D:\kantesh mini project\SmartRoom-AI`  
**Status Classification:** **PASS** (Root causes diagnosed & resolved)

---

## 1. Root Causes Discovered & Repaired

| Symptom Reported | Exact Code Root Cause | Fix Applied |
|---|---|---|
| **Wi-Fi connected, yet dashboard showed `AI: OFFLINE FALLBACK`** | `frontend/js/app.js` conflated zero configured cloud API keys + stopped Ollama into `localOk ? "AI: LOCAL OLLAMA" : "AI: OFFLINE FALLBACK"`. Meanwhile `voice_assistant/ai_engine.py` `probe_ollama(allow_lazy_start=False)` never auto-started `ollama serve` when `127.0.0.1:11434` was down, and no separate internet reachability probe existed. | Added `AIEngine.probe_internet()` (TCP reachability independent of AI/ESP32), implemented automatic background `ollama serve` startup inside `probe_ollama(allow_lazy_start=True)` on `localhost:11434`, raised cold-start `/api/chat` timeout to `35.0s`, and separated **Internet** vs **Local Ollama** vs **Hardware** badges in **More → Advanced**. |
| **Unfamiliar questions (`Why does MQ-135 need preheating?`, `How can I improve Wi-Fi?`) skipped AI** | `voice_assistant/command_parser.py` matched naive substrings (`"wi-fi"`, `"mq-135"`, `"temperature"`, `"humidity"`) regardless of sentence structure, trapping educational questions before Priority 5 (`general_chat`). | Tightened Wi-Fi intent triggers and added an educational-question guard (`why does`, `how does`, `explain`, `compare`, `what causes`, `define`) before Priority 3 sensor keyword fallbacks while preserving live room queries. |
| **`llama3.2:1b` parroted offline refusal even when online** | Canned offline replies (`"I'm offline for general chat right now..."`) saved into `voice_history` were injected back into `recent_turns[-5:]`, causing `llama3.2:1b` to echo the offline message (`fallback_used=false`). | Added `AIEngine._is_canned_offline_reply()` filtering inside `_build_chat_messages()` and `_build_gemini_payload()`. Verified `llama3.2:1b` & `qwen2.5:3b` answer cleanly afterward. |
| **Lower accuracy on complex math & explanations** | Default Ollama routing kept `llama3.2:1b` even when `qwen2.5:3b` was installed (`llama3.2:1b` scored `1/3` in benchmark vs `qwen2.5:3b` **`3/3`**, `100%`). | Updated `AIEngine._select_ollama_model()` to keep `llama3.2:1b` for fast lightweight turns and automatically promote explanations/math/JSON planning to `qwen2.5:3b` when installed and free RAM $\ge$ `1.8 GB`. |
| **Text appeared, spoken audio silent or cut off** | `frontend/js/app.js` had a `2,000 ms` `AbortController` timeout on `/api/voice/tts`; `routes.py` `SpeakRequest.text` had `max_length=800` (returning `HTTP 422` on normal AI answers); `/api/voice/tts` returned `HTTP 503` when offline/opted-out; browser `audio.play()` / `speechSynthesis` hit silent `NotAllowedError` autoplay blocks; `pyttsx3` lacked a single STA COM worker thread; and raw `[general_chat]` bracket tags polluted output. | Extended `SpeakRequest.text` to `4000` chars; `/api/voice/tts` falls back automatically to offline **Piper WAV** (`audio/wav`); added `9000 ms` client timeout, gesture audio-unlock + `"Enable Sound"` recovery, `clean_text_for_speech()` tag/markdown stripping, dedicated `_SapiSpeechWorker` COM STA thread, and `90%` default application volume without mutating Windows master volume. |
| **Repeated unintended launches of `music.youtube.com`** | `voice_assistant/laptop_controller.py` (`laptop_play_music`) hardcoded `https://music.youtube.com/search?q=...`. | Removed `music.youtube.com` routing completely; all video/play commands target `https://www.youtube.com/` via `BrowserController` & `DesktopController`. |

---

## 2. Live Verification Status
- **Auto-start & Internet Separation (`/api/ai/status`):** **PASS** (`internet_reachable: true`, `offline_ollama_ready: true`, `9` local models discovered).
- **155+ Diverse Requests Routing (`tests/test_phase25_26_jarvis_repair.py`):** **PASS** (`83/83` full pytest suite passing).
