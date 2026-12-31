# NOVA AI — Lightweight Speech Recognition & TTS Evaluation (Intel Core i5 / 8 GB RAM)

## 1. Speech-to-Text (STT) Comparison

| Engine | RAM Footprint (CPU) | English | Hindi | Kannada | Recommendation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Vosk (`vosk-model-small-*`)** | ~150–300 MB RAM | **Supported** (`vosk-model-small-en-us-0.15`, ~40 MB) | **Supported** (`vosk-model-small-hi-0.22`, ~42 MB) | **Not available** in official small Vosk models | **Primary offline engine** for English & Hindi device commands (fast CPU startup, low RAM). |
| **Faster-Whisper (`tiny` / `base`)** | ~500 MB – 1.2 GB RAM | Supported | Supported | Supported (variable accuracy on `tiny`; better on `small`) | **Optional multilingual fallback** when Kannada offline STT is required. |
| **Browser Web Speech API (Chrome/Edge)** | Minimal local RAM | Supported | Supported | Supported | Built into the Glassmorphism PWA Push-to-Talk button (`frontend/js/app.js`) when browser/internet speech service is available. |

## 2. Offline Text-to-Speech (TTS) on This Windows 11 Machine
Verified empirically via `pyttsx3` (Windows SAPI5):
- **Installed Offline Voices:** `Microsoft David Desktop (en-US)`, `Microsoft Zira Desktop (en-US)`
- **Hindi / Kannada SAPI5 Voices:** **Not installed** on this system. `OfflineTTS.speak()` reports missing voices honestly instead of pretending to speak Hindi/Kannada offline.

## 3. Security Architecture
- Online general AI (`OpenAI` / `Gemini`, configured only via `.env`) is **strictly isolated** from GPIO execution.
- Hardware control always routes through `voice_assistant/command_parser.py` -> `RoomController.set_device(...)` allowlisted handlers.
