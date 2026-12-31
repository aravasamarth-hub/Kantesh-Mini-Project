# Voice Recognition & Audio Playback Report (Phase 25–26)

**Repositories Evaluated & Integrated:**
- Online Neural TTS: `edge-tts` (`https://github.com/rany2/edge-tts`) — verified `en-IN-PrabhatNeural` (Male) & `en-IN-NeerjaNeural` (Female) via `edge-tts --list-voices`
- Offline Neural TTS: `piper-tts 1.9.3` (`https://github.com/OHF-Voice/piper1-gpl`) + official `rhasspy/piper-voices` (`en_US-ryan-low` Male, `CC BY-NC-SA 4.0`; `en_US-amy-low` Female, Apache/CC BY Mimic3)
- Offline Windows COM SAPI5: Single dedicated STA thread (`_SapiSpeechWorker`, `CoInitializeEx(COINIT_APARTMENTTHREADED)`) driving `Microsoft David` (Male) & `Microsoft Zira` (Female)
- Wake Word & Offline STT: `openWakeWord` (`hey_jarvis_v0.1.onnx`) + `Vosk` (`vosk-model-small-en-in-0.4`, `vosk-model-small-hi-0.22`)

---

## 1. Voice Pipeline Classification

| Feature / Stage | Classification | Observed Evidence |
|---|---|---|
| **Online Neural Male & Female Voices (`Prabhat` / `Neerja`)** | **PASS** | `edge-tts` synthesized `en-IN-PrabhatNeural` (`21,456` bytes MP3) & `en-IN-NeerjaNeural` (`22,320` bytes MP3). Privacy disclosure shown in **More → Advanced**. |
| **Offline Piper Male & Female WAV (`ryan-low` / `amy-low`)** | **PASS** | Synthesized `74,796` bytes (`Male`) & `103,980` bytes (`Female`) WAV (`RIFF`), and `/api/voice/tts` automatically returned `X-TTS-Provider: piper-offline` (`200 OK`) when Edge failed/offline! |
| **Long AI Speech Fix (`max_length` > 800 chars)** | **PASS** | Fixed `HTTP 422` failure on long AI answers: `2,884`-char AI explanation on Artificial Intelligence synthesized cleanly (`5,080,620` bytes WAV, `HTTP 200`). |
| **Dedicated SAPI5 COM STA Worker (Laptop Speaker)** | **PASS** | `TTS_MS_EN-US_DAVID_11.0` (`spoken: true`) and `TTS_MS_EN-US_ZIRA_11.0` (`spoken: true`) verified from worker thread with `0.9` (`90%`) default volume (Windows master volume untouched). |
| **Voice Switching Commands & Dashboard UI** | **PASS** | `"Switch to female voice"` & `"Switch to male voice"` update SQLite `user_preferences`, `OfflineTTS`, and `Male ✓` / `Female ✓` buttons immediately. |
| **Offline Vosk EN-IN Phonetic & 17-Command Decoding** | **PASS** | Verified in `tests/test_phase23_corrections.py` & Phase 24 (`17/17` SAPI5 WAV → Vosk EN-IN commands matched). `faster-whisper` skipped (not needed for light 8–16 GB RAM budget alongside Ollama + Vosk). |
| **Conversation Follow-Up & Memory (`ConversationMemoryManager`)** | **PASS** | `"Explain ESP32"` → `"How many pins does it have?"` routed cleanly on `qwen2.5:3b` with injected topic context. |
| **Audible Confirmation from Your Speakers & Live Room Mic** | **UNVERIFIED** | Software pipeline & SAPI5 drivers executed cleanly; awaits your final listening confirmation in Edge (`http://127.0.0.1:8000`) & spoken `"Hey Jarvis"` live check. |
