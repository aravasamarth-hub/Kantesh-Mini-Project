# Final Live Hardware Integration & Test Report (Phase 27–28)

**Timestamp:** `2026-12-30 22:03 IST`  
**Project:** `MULTI-LOCATION IoT AIR QUALITY MONITORING NETWORK — JARVIS AI`  
**Workspace:** `D:\kantesh mini project\SmartRoom-AI`  
**Hardware Mode:** Active (`SMARTROOM_MODE=hardware`, Laptop URL `http://127.0.0.1:8000`, LAN URL `http://10.104.161.49:8000`)

---

## 1. Final Verification Summary Table

| Component / Requirement | Classification | Verified Empirical Measurement |
| :--- | :--- | :--- |
| **ESP32 DevKit V1 (`COM4`, CP210x)** | **PASS** | `USB\VID_10C4&PID_EA60\0001`. Flashed [16_jarvis_v2_triled_mq2_oled.ino](firmware/component_tests/16_jarvis_v2_triled_mq2_oled/16_jarvis_v2_triled_mq2_oled.ino) (`360,448 B` binary, `ESP32_UPLOAD_RC=0`, `serial_error_count=0`, `brownout_count=0`). |
| **Arduino UNO (`COM3` / `COM6`, CH340)** | **PASS** | `USB\VID_1A86&PID_7523`. Auto-detected dynamically on **`COM6`** (`Polarity=ACTIVE_HIGH`, `10 s` watchdog, `60 s` minimum anti-chatter runtime, `fan_on=True`, `TEMP_HIGH_ON`). |
| **DHT22 (`GPIO4`)** | **PASS** | `32/32` valid samples over `64.5 s` (`0` NaNs): Temp `31.50 – 31.60 °C` (avg `31.55 °C`), Humidity `48.80 – 53.50 %` (avg `49.87 %`). |
| **PIR Motion (`GPIO27`)** | **PASS** | Completed `60 s` stabilization (`pir_ready=true`), observed live transitions and `30 s` `AUTO OFF` lighting countdown (`GPIO23`). |
| **MQ-135 Air Quality (`GPIO32`)** | **PASS** | ADC `182 – 203` (avg `194.1`), `299 – 313 mV`, status `OK_UNCALIBRATED` (honest raw/mV only; zero fake AQI or ppm). |
| **MQ-2 Gas Sensor (`GPIO35`)** | **PASS** | `25/25` valid samples (`238 – 258` raw ADC, avg `242.4`, `344 – 359 mV`), stabilized `WARMING_UNCAL` -> `OK_UNCALIBRATED` (`+50` ADC spike alert, `45%` leak relay interlock, voice query verified). |
| **SSD1306 OLED (`0x3C`, 5 Pages)** | **PASS** | Visually confirmed on hardware and verified via serial telemetry: all `5` pages (`1/5 ENV`, `2/5 AIR`, `3/5 MOT`, `4/5 FAN`, `5/5 SYS`) + `OLED_AUTO`. |
| **Tri-Color LEDs (`GPIO18/23/19`)** | **PASS** | Visually confirmed on hardware and verified via API/serial: `GREEN -> YELLOW -> RED` test sequence + automatic restoration to `GREEN` (idle healthy) / `YELLOW` (motion countdown). |
| **12V Fan Relay (`COM3`, `D7` Active-HIGH)** | **PASS** | Physically confirmed by user + verified live transitions: Manual `OFF -> ON -> AUTO`, where ambient `31.6 – 31.7 °C >= 30.0 °C` automatically commanded `FAN_ON` (`TEMP_HIGH_ON`). No `D2` contact feedback pin; commanded state reported honestly. |
| **Physical Buzzer (`D5` `GPIO5`)** | **PASS** | Routed exclusively to **ESP32 `D5` (`GPIO5`)** (`D5_BEEP3`, `D5_BEEP4`, `D5_ON`, `D5_OFF`) with Laptop `winsound` muted in hardware mode; `GPIO25` stays safely locked OFF. |
| **Telegram Smartphone Alerts (`@Sir_Kantesh_bot`)** | **PASS** | Token configured locally in `.env`, private chat linked, welcome message (`WELCOME_SEND ok=True`) and live hardware environmental report (`sent=True`, bucket `2026-12-30T22:00`, `last_error=None`) delivered cleanly. |
| **JARVIS AI + Ollama (`llama3.2:1b`) & Audio** | **PASS** | `15` audio input / `13` output devices detected; hardware voice queries `67.0 – 188.9 ms`; live Ollama `general_chat` response `9,377.4 ms`. Physical human wake-word speaking check awaits interactive mic test. |
| **Multi-Location DB & CSV Export** | **PASS** | `room_1` registered as `NODE_01 — Physical Monitoring Station` (`hardware`, `online=true`) alongside isolated `SIM_NODE_01..03`. CSV export verified. |
| **Dashboard UI (`Desktop 1280×800` & `Mobile 390×844`)** | **PASS** | Playwright visual inspection verified live temperature (`31.7 °C`), fan `COMMANDED ON`, `0` console errors, `0` HTTP errors, `0` horizontal overflow. |
| **Live Soak Window Measured** | **64.5 s SOAK PASS** *(30-min soak not yet elapsed)* | Observed continuous `64.5 s` hardware telemetry window (`0` NaNs, `0` disconnects, `0` brownouts). Leave JARVIS running `30 min` in `hardware` mode to complete full thermal soak. |

---

## 2. Host Resource Footprint (Measured Live)
- System RAM: `15.61 GB` total (`1.65 GB` free during concurrent Ollama + Edge + JARVIS stack)
- FastAPI Backend: ~`258.8 MB` RSS (`253.5 + 5.3 MB` launcher/worker)
- Voice Tray Service: ~`361.3 MB` RSS (`355.1 + 6.2 MB` launcher/worker)
- Ollama Host (`llama3.2:1b` ready): ~`57.7 MB` RSS idle daemon

---

## 3. Cold-Boot Safety Note
- `.env` keeps `ALLOW_RELAY_ACTIVATION=false` as the safe cold-boot default (`test_phase8_serial_bridge.py` invariant). When rebooting or starting fresh, click **Unlock Controls** on the dashboard (or toggle the safety lock after confirming 12 V wiring) to re-enable live relay activation.
