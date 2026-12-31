# FAN POLARITY VERIFICATION REPORT — Phase 29

## 1. Root Cause Confirmed

- **Hardware Evidence (Phase 6 `11b_relay_auto_detect.ino`):** `5/5` switching cycles proved the 5V single-channel relay module is **`ACTIVE_LOW`** (`D7=LOW -> relay CLOSED/energized`, `D7=HIGH -> relay OPEN/de-energized`).
- **Pre-Phase-29 Bug:** `firmware/component_tests/14_uno_combined_controller/14_uno_combined_controller.ino` had `const bool RELAY_ACTIVE_LOW = false;` (`ACTIVE_HIGH`), so:
  - `FAN_ON` drove `D7=HIGH` -> physically opened the relay (**Fan OFF**).
  - `FAN_OFF` drove `D7=LOW` -> physically closed the relay (**Fan ON**).
- **Control Chain Audit (Single Source of Truth):**
  - `backend/services/serial_bridge.py`: Sends logical commands `FAN_ON` (when `desired_on=True`) and `FAN_OFF` (when `desired_on=False`). Zero electrical inversion in backend.
  - `backend/services/room_controller.py` & `backend/automation/engine.py`: Use logical `fan_on: bool`, hysteresis `>= 30.0°C -> ON`, `<= 28.0°C -> OFF`, retain state between `28°C` and `30°C`, manual override priority until AUTO restored, and combustible gas (`MQ-2`) relay interlock. Zero electrical inversion.
  - `frontend/js/app.js`: Displays `Turn ON` / `Turn OFF` / `Auto` against logical backend `fan_on` / `relay_commanded`. Zero label inversion.

## 2. Firmware Fix Applied (`14_uno_combined_controller.ino`)

- Set `const bool RELAY_ACTIVE_LOW = true;` (`RELAY_ON_LEVEL = LOW`, `RELAY_OFF_LEVEL = HIGH`).
- Safe startup: `digitalWrite(PIN_RELAY_IN, RELAY_OFF_LEVEL);` (`HIGH` = relay OFF) **before** `pinMode(PIN_RELAY_IN, OUTPUT);`.
- Communication loss / 10-second watchdog (`WATCHDOG_TIMEOUT_MS = 10000UL`): executes `setRelaySafe(false)` (`D7 = HIGH` = relay OFF).
- Safety lock (`ALLOW_RELAY_ACTIVATION=false` on boot in `.env`): blocks `FAN_ON` and enforces `FAN_OFF`.

## 3. Verification Matrix

| Check | Result | Notes |
|---|---|---|
| Firmware compilation (`arduino:avr:uno`) | **PASS (`UNO_COMPILE=0`)** | `3678` bytes flash (`11%`), `284` bytes RAM (`13%`) |
| Polarity, single source of truth & lock unit tests (`pytest`) | **PASS** | `tests/test_phase12_performance_and_ui.py` & `tests/test_phase29_full.py` |
| Unloaded relay dry-test on UNO (`COM6`, 12V disconnected) | **UNVERIFIED (Pending Flash Approval)** | Requires user confirmation to upload `14_uno_combined_controller.ino` |
| Powered 12V fan ON / OFF / AUTO / Voice / Watchdog | **UNVERIFIED (Pending Flash Approval)** | Perform only after unloaded relay click confirms **COM + NO** closes on `FAN_ON` |
