# Friend's Laptop Installation & Antigravity Setup Guide

Use this guide to reproduce the complete **JARVIS AI — SmartRoom** environment from `Kantesh-Mini-Project` on another Windows 11 laptop.

## Part 1: Prerequisites to Install on the New Laptop

1. **Git for Windows:** `https://git-scm.com/downloads`
2. **Python 3.12 (64-bit):** `https://www.python.org/downloads/` *(check "Add Python to PATH" during installation)*
3. **Node.js LTS (optional, for syntax/Playwright checks):** `https://nodejs.org/`
4. **Ollama (for offline local AI):** `https://ollama.com/download`
5. **USB-Serial Drivers (only if connecting physical ESP32/Arduino hardware):**
   - Silicon Labs **CP210x** VCP driver (ESP32 DevKit V1)
   - **CH340** USB-Serial driver (Arduino UNO clone)

## Part 2: Clone & Automated Python Setup

Open **PowerShell** on your friend's laptop and run:

```powershell
git clone https://github.com/aravasamarth-hub/Kantesh-Mini-Project.git
cd Kantesh-Mini-Project
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -InstallArduinoCli -InstallEsp32Core
```

*(Omit `-InstallArduinoCli -InstallEsp32Core` if your friend only wants Simulation Mode without ESP32/Arduino firmware compilation.)*

## Part 3: Download Free Local AI & Voice Models

1. **Local LLM (Ollama):**

```powershell
ollama pull llama3.2:1b
ollama pull qwen2.5:3b
```

2. **Offline Speech-to-Text (Vosk):** Download and extract into `models\` inside the cloned repository:
   - `vosk-model-small-en-in-0.4` -> `models\vosk-model-small-en-in-0.4\`
   - `vosk-model-small-hi-0.22` (optional Hindi) -> `models\vosk-model-small-hi-0.22\`
3. **Offline Neural TTS (Piper, optional — Edge TTS online + Windows SAPI5 offline already work automatically):**
   - Place `en_US-ryan-low.onnx` (+ `.onnx.json`) and `en_US-amy-low.onnx` (+ `.onnx.json`) inside `models\piper\`.

## Part 4: Configure `.env` & Run

1. Open `.env` (auto-created from `.env.example` by `setup.ps1`).
2. Set `SMARTROOM_ADMIN_USERNAME` and `SMARTROOM_ADMIN_PASSWORD` to a local login password.
3. Choose mode:
   - **No hardware attached:** `SMARTROOM_MODE=simulation`
   - **With ESP32 + UNO attached:** `SMARTROOM_MODE=hardware`
4. Optional Telegram phone reports:

```powershell
.\.venv\Scripts\python.exe scripts\setup_telegram.py
```

5. Start and verify:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\jarvis_proc.py start --sim --open
```

## Part 5: Required Antigravity IDE Extensions

Install these extensions in Antigravity IDE (Extensions sidebar -> `Ctrl+Shift+X`):

| Extension | Extension ID | Purpose |
| --- | --- | --- |
| Python | `ms-python.python` | `.venv` interpreter & pytest runner |
| Pylance | `ms-python.vscode-pylance` | Python type & import checking |
| SonarQube for IDE | `SonarSource.sonarlint-vscode` | Live Python & C++ code quality analysis |
| C/C++ | `ms-vscode.cpptools` | ESP32 / Arduino `.ino` IntelliSense |
| Markdownlint | `DavidAnson.vscode-markdownlint` | Clean Markdown documentation formatting |
| Microsoft Edge Tools | `ms-edgedevtools.vscode-edge-devtools` | HTML/CSS accessibility & browser compatibility |
| Playwright Test | `ms-playwright.playwright` | Multi-viewport dashboard UI verification |

## Part 6: Ready-to-Use Antigravity Prompt for Your Friend's Laptop

Open the cloned `Kantesh-Mini-Project` folder in **Antigravity IDE** and paste this prompt:

```text
Set up and verify this cloned JARVIS AI SmartRoom project in my local Windows workspace:

1. Verify Python 3.12+ and run scripts\setup.ps1 cleanly to prepare .venv and .env (never overwrite an existing .env or fabricate credentials).
2. Verify all Python packages in requirements.txt and run the full pytest -q regression suite to confirm 100% pass.
3. Check whether Ollama is running on localhost:11434 with llama3.2:1b (or guide me if models still need downloading) and check whether models\ contains Vosk/Piper offline voice models.
4. Detect any connected ESP32 (CP210x) or Arduino UNO (CH340) USB COM ports cleanly without flashing firmware automatically unless I authorize it.
5. Start the dashboard using scripts\jarvis_proc.py in hardware mode if boards are connected, or simulation mode if no boards are attached, verify http://127.0.0.1:8000/api/health and /ws/live, and report exact verified results plus any remaining setup steps for me.
```
