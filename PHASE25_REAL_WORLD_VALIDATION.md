# Phase 25 — Real-World JARVIS & Hardware Validation Report

**Project:** `MULTI-LOCATION IoT AIR QUALITY MONITORING NETWORK` (`JARVIS AI — SmartRoom AI`)  
**Workspace:** `D:\kantesh mini project\SmartRoom-AI`  
**Backup Verified:** `D:\kantesh mini project\SmartRoom-AI_backup_20261230_1225`  
**Live Dashboard:** `http://127.0.0.1:8000` (Hardware Mode, `auth_enabled: true`, `STARTUP_STATUS=DISABLED`)

---

## 1. Classification Matrix (Honest Empirical Status)

| # | Phase 25 Objective | Classification | Verified Evidence |
|---|---|---|---|
| 1a | JARVIS startup, restart & live mic device probe | **PASS** | `scripts/jarvis_proc.py restart` & `status` verified `health_status: jarvis_running`, `voice_healthy: true`; `Microphone Array (Intel® Smart Audio)` & `openWakeWord` (`hey_jarvis_v0.1.onnx`) loaded (`rms=343.83`). |
| 1b | Natural human room voice wake-word test | **UNVERIFIED** | Requires your spoken `"Hey Jarvis"` into the laptop microphone (see Section 6, Step 1). |
| 2 | Offline voice, laptop automation, memory, timers, local AI & speaker | **PASS** | `12/12` live `/api/voice/command` offline queries (`18.59–40.67 ms`), Notepad launch/termination + screenshot confirmation gate, SQLite memory save/recall/forget, `60 s` SQLite timer, live Ollama `llama3.2:1b` reply (`4,084.5 ms` after context-poisoning fix), audible SAPI5 male TTS (`4,234.5 ms`). |
| 3 | Telegram credential configuration check (zero secrets exposed) | **PASS** (Check) / **UNVERIFIED** (Setup) | Checked `.env` via `dotenv_values`: `TELEGRAM_BOT_TOKEN` (`len=0`, `present=false`) & `TELEGRAM_CHAT_ID` (`present=false`) are not configured yet. Zero credentials printed. |
| 4 | Real phone delivery (welcome, report, 3×5 min, sim emergency/ack/recovery) | **UNVERIFIED** | Cannot deliver to Telegram phone until Step 2 local setup (`scripts/setup_telegram.py`) enters your `@BotFather` token + chat ID. |
| 5 | Restart persistence & anti-duplicate protection | **PASS** (Software) / **UNVERIFIED** (Live Phone) | Verified `notification_state.last_report_bucket`, `emergency_acknowledged` persistence across restarts, `_flush_lock` & `jarvis_proc.py restart` cleanly (`76/76` pytest pass). |
| 6 | Hardware-independent operation (`ESP32` & `UNO` disconnected) | **PASS** | Live COM ports `[]`; `/api/state` returns `esp32_connected=false`, `uno_connected=false`, `led_color="OFFLINE"`, `temperature_c=null`; voice queries report offline honestly without crashes or fake metrics. |
| 7 | Resolve conflicting ESP32 connection docs vs live state | **PASS** | Reconciled [SETUP_STATUS.md](SETUP_STATUS.md) (`Historical Phase 1–14` vs `Current Disconnected State`) and reconciled Phase 17 (`led_color="YELLOW"`) vs Phase 24–25 (`led_color="OFFLINE"`). |
| 8 | Process ownership: explain 2 backend & 2 voice PIDs | **PASS** | Verified via `psutil`: Windows `uv` `.venv` trampoline wrappers spawn the CPython runtime child (`1` logical Uvicorn `:8000` listener + `1` logical `tray_app` holding `.voice_tray.lock`). |
| 9–10 | Physical hardware readiness, buzzer/5V safety & relay lock | **COMPILE ONLY** / **UNVERIFIED** | Microcontrollers disconnected, [16_jarvis_v2_triled_mq2_oled.ino](firmware/component_tests/16_jarvis_v2_triled_mq2_oled/16_jarvis_v2_triled_mq2_oled.ino) compiled only (**not flashed**), `ALLOW_RELAY_ACTIVATION=false`, `MQ2_ENABLED=false`, `BUZZER_GPIO_VERIFIED=false`. |
| 11 | Three simulated monitoring locations (`SIM_NODE_01..03`) | **SIMULATED** | Isolated DB telemetry, `GREEN`/`YELLOW`/`RED` alerts (`SIM_NODE_03` emergency while `room_1` stays `OFFLINE`), & fixed cross-mode `GET /api/history` / `export.csv?location_id=SIM_NODE_03`. |
| 12 | Final demonstration dashboard & regression suite | **PASS** | `node --check` (`JS_EXIT=0`), Playwright desktop (`1280×800`) + mobile (`390×844`) (`0` errors, `0px` overflow, 4 nodes rendered), **`76 passed, 0 failed in 30.57s`**. |

---

## 2. Phase 25 Software Bugs Found & Fixed During Real Testing

1. **Cross-Mode Multi-Location History & CSV Export Bug ([routes.py](backend/api/routes.py)):**
   - **Found:** When the backend was in `hardware` mode (`controller.mode == "hardware"`), querying `/api/history?location_id=SIM_NODE_03` or `/api/history/export.csv?location_id=SIM_NODE_03` defaulted `target_mode` to `"hardware"`, returning **0 data rows** for simulated nodes stored under `mode="simulation"`.
   - **Fixed:** Added `_resolve_history_mode(mode, location_id)` so explicit simulated nodes (`node_type == "simulated"`) resolve to `"simulation"` automatically while `room_1` retains strict Hardware/Simulation separation. Added regression assertion in [test_phase24_validation.py](tests/test_phase24_validation.py).
2. **Canned Offline Reply Context Poisoning ([ai_engine.py](voice_assistant/ai_engine.py)):**
   - **Found:** When prior turns in `voice_history` contained the deterministic offline message (`"I'm offline for general chat right now, Sir..."`), `llama3.2:1b` saw those assistant turns in `recent_turns[-5:]` and parroted the offline message even after Ollama came online (`4,297 ms`, `fallback_used=false`).
   - **Fixed:** Added `AIEngine._is_canned_offline_reply()` filtering in `_build_chat_messages()` and `_build_gemini_payload()`. Re-testing with live `llama3.2:1b` produced a genuine sensor explanation in `4,084.5 ms` (`provider="ollama"`, `fallback_used=false`). Added regression test in [test_phase24_validation.py](tests/test_phase24_validation.py).

---

## 3. Process Architecture Verification (Item 8)

Inspection via `psutil` confirmed **why `jarvis_pids.json` lists two PIDs per service with zero logical duplicates**: Windows `uv` virtual environments wrap `python.exe` / `pythonw.exe` inside a lightweight ~5 MB trampoline binary that spawns the real CPython binary under `%APPDATA%\uv\python\...`:

- **Before Restart (`24864/28796` after restart `[17380, 28716]`):**
  - **Parent Wrapper (`.venv\Scripts\python.exe`)**: `~4.8 MB` RSS, **0 network sockets** — launcher stub only.
  - **Child Runtime (`uv\python\cpython-3.12.16...\python.exe`)**: `~57.9 MB` RSS, **sole socket listener on `0.0.0.0:8000 (LISTEN)`**.
- **Voice Assistant Tray (`[3028, 27484]`):**
  - **Parent Wrapper (`.venv\Scripts\pythonw.exe`)**: `~5.6 MB` RSS — GUI stub only.
  - **Child Runtime (`uv\python\cpython-3.12.16...\pythonw.exe`)**: `~201.9 MB` RSS — **sole holder of `data/.voice_tray.lock`**.

---

## 4. Documentation Reconciliation (Item 7)

- **Actual Live State Verified Now:** `serial.tools.list_ports.comports() == []` (`0` USB serial boards attached), `GET /api/state` returns `esp32_connected=false`, `uno_connected=false`, `led_color="OFFLINE"`, `temperature_c=null`, `humidity_pct=null`, `gas_raw=null`, `mq2_raw=null`.
- **Conflict Resolution:**
  - Updated [SETUP_STATUS.md](SETUP_STATUS.md) header & Section 4 (`Detected Hardware`) so Phase 1–14 captures on `COM4`/`COM3` are explicitly marked **historical** while Phases 24–25 reflect **0 connected COM ports**.
  - Prior Phase 17 reports ([FINAL_TEST_REPORT.md](FINAL_TEST_REPORT.md), [JARVIS_TEST_REPORT.md](JARVIS_TEST_REPORT.md)) recorded `led_color="YELLOW"` when ESP32 was offline; Phase 24+ automation intentionally supersedes this with **`led_color="OFFLINE"`** (`HARDWARE OFFLINE (UNVERIFIED)`).

---

## 5. Physical Hardware Diagnostics & Safety Interlocks (Items 9–10)

All microcontrollers remain **disconnected**, firmware uploading remains **paused**, and actuators remain **software/firmware locked**:

| Target | Pin / Port | Safety Gate / Pre-Connect Requirement |
|---|---|---|
| ESP32 DevKit V1 | `COM4` (CP210x `VID_10C4:EA60`) | Candidate [16_jarvis_v2_triled_mq2_oled.ino](firmware/component_tests/16_jarvis_v2_triled_mq2_oled/16_jarvis_v2_triled_mq2_oled.ino) is **COMPILE ONLY** (`GPIO34` earlier measured `165.2 mV` fault on `10b` divider check — avoid `GPIO34`). |
| DHT22 | `GPIO4` | Verify `3.3 V`, `GND`, pull-up seating (resolved earlier `0.0 °C` seating note). |
| HC-SR501 PIR | `GPIO27` | `INPUT_PULLDOWN`, 60 s warm-up stabilization before trusting motion state. |
| SSD1306 OLED | `GPIO21` (SDA), `GPIO22` (SCL) | `0x3C` at `100 kHz`, `3.3 V`. |
| MQ-135 | `GPIO32` | Mandatory `10k + 10k` voltage divider; uncalibrated raw ADC + mV only. |
| MQ-2 | `GPIO35` | `MQ2_ENABLED=false`; requires `10k + 10k` divider + USB 5 V rail brownout budget check before enabling alongside MQ-135. |
| Tri-Color LEDs | `GPIO18` (Green), `GPIO23` (Yellow), `GPIO19` (Red) | Verify **220 ohm series resistors** on all 3 pins before energizing. |
| HYDZ 5V Buzzer | `GPIO5` (`D5_BEEP3`) / `GPIO25` | `GPIO25` has `BUZZER_GPIO_VERIFIED=false`. **Critical Note:** In [16_jarvis_v2_triled_mq2_oled.ino](firmware/component_tests/16_jarvis_v2_triled_mq2_oled/16_jarvis_v2_triled_mq2_oled.ino), `D5_BEEP3` (`GPIO5`) drives `GPIO5` directly when commanded. Do **not** wire or trigger an unverified 5 V buzzer directly from ESP32 GPIO without measuring coil/driver current (`<= 12–20 mA`) or adding an NPN transistor driver (`2N2222`/`BC547` + `1k` base resistor). Keep laptop speaker (`winsound`) as primary safe alarm. |
| Arduino UNO Relay | `COM3` (CH340 `D7`) | **Critical Note:** `14_uno_combined_controller.ino` source specifies `RELAY_ACTIVE_LOW = false` (`ACTIVE_HIGH`), while earlier physical testing reported inverted fan behavior before flashing was paused. Keep **`ALLOW_RELAY_ACTIVATION=false` locked** and keep the 12 V fan adapter unplugged until relay dry-switching polarity on `D7` is verified with zero 12 V load. |

---

## 6. Guided Next Steps (One Step at a Time)

Proceed **one step at a time** and reply after completing **Step 1**:

1. **Step 1 — Real Microphone Wake-Word & Voice Check (Now):**
   - With `http://127.0.0.1:8000` open (and tray orb running in Windows taskbar), say cleanly near your laptop mic: **"Hey Jarvis"** -> wait for **"Yes Sir, I am listening."** -> ask **"What is the time?"** and **"What is the room temperature?"** -> tell me whether it woke reliably and spoke cleanly from your natural voice.
2. **Step 2 — Private Local Telegram Onboarding (After Step 1):** Run `.\.venv\Scripts\python.exe scripts\setup_telegram.py` in local PowerShell (never paste tokens into chat) -> send `/start` -> test live delivery (`welcome`, report, 3×5-min scheduled reports, simulated emergency/ack/recovery, restart test).
3. **Step 3 — Physical Hardware Reconnect & Wiring Verification (Last):** Connect ESP32 (`COM4`) and Arduino UNO (`COM3`) only when ready, confirm `220 Ω` resistors (`GPIO18/23/19`), MQ-2 divider (`GPIO35`), buzzer transistor driver / current safety, and UNO `D7` polarity before authorizing firmware flashing.
