# REGRESSION TEST REPORT — Phase 31 & 32 Verification

- **Project:** `SmartRoom-AI`
- **Workspace:** `D:\kantesh mini project\SmartRoom-AI`
- **Hardware State:** Offline check (`serial.tools.list_ports.comports()` detected zero USB serial devices; zero physical flashing performed).

## 1. Firmware Compilation Verification (`arduino-cli --warnings all`)

| Target | Sketch | Baseline Before Cleanup | After Cleanup | Exit Code |
| --- | --- | --- | --- | --- |
| ESP32 DevKit V1 (`esp32:esp32:esp32`) | `16_jarvis_v2_triled_mq2_oled.ino` | Flash: `362,469` bytes (`27%`) / RAM: `25,640` bytes (`7%`) | Flash: `362,085` bytes (`27%`) / RAM: `25,544` bytes (`7%`) | `0` (PASS) |
| Arduino UNO (`arduino:avr:uno`) | `14_uno_combined_controller.ino` | Flash: `3,672` bytes (`11%`) / RAM: `284` bytes (`13%`) | Flash: `3,672` bytes (`11%`) / RAM: `284` bytes (`13%`) | `0` (PASS) |

## 2. Automated Python Test Suite (`pytest -q`)

- **Command:** `.\.venv\Scripts\python.exe -m pytest -q`
- **Result:** `99 passed, 2 warnings in 69.02s` (`0` failures, `0` skipped, `0` errors).
- **Coverage Scope:** Phase 8–30 serial bridge, FastAPI endpoints, authentication, SQLite stats, performance budgets, Tri-LED 8-combo controls, OLED control, D5 buzzer, TTS fallback, and Telegram security.

## 3. JavaScript, HTML, CSS & Markdown Verification

- **JS Syntax:** `node --check frontend\js\app.js` -> Exit `0` (PASS).
- **HTML/CSS Audit:** Zero inline `style=` attributes, zero buttons without `type`, accessible input/table labels, `apple-touch-icon` linked, WCAG AA button/banner contrast `>= 5.7:1`.
- **Playwright Live UI QA (`1920x1080`, `1366x768`, `390x844`):** Zero console/page/HTTP errors, WebSocket live updates, Light/Dark toggle, and zero horizontal overflow (`scrollWidth == clientWidth`).

## 4. Deferred Physical Hardware Checks

- Because `COM4` (ESP32 CP210x) and `COM6` (Arduino UNO CH340) returned empty in `serial.tools.list_ports.comports()`, live physical controller tests, sensor telemetry capture, and 30-minute hardware stability testing remain pending until hardware is plugged in.
