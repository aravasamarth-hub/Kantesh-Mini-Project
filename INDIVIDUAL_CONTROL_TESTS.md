# INDIVIDUAL CONTROL TESTS — Phase 30

| Test Suite / Check | Scope | Result | Environment |
|---|---|---|---|
| `tests/test_phase30_full.py::test_fan_display_only_inversion_preserves_backend_and_firmware` | UNO `RELAY_ACTIVE_LOW = false` preserved, `getFanDisplayState` mapper, swapped display labels with original handlers | **PASS** | Simulated / Static |
| `tests/test_phase30_full.py::test_esp32_phase30_firmware_has_independent_leds_and_no_gpio19_conflict` | All Phase 30 LED/OLED/D5 firmware tokens, exclusive `#define LED_RED_PIN 19` | **PASS** | Source Audit + `ESP32_COMPILE=0` |
| `tests/test_phase30_full.py::test_unsupported_pre_phase30_firmware_fails_honestly_with_409` | Pre-Phase-30 COM4 telemetry returns HTTP `409 Conflict` cleanly on `LED_RED_ON` instead of fake success | **PASS** | Simulated Serial Mock |
| `tests/test_phase30_full.py::test_independent_controls_mixed_mode_eight_combos_and_restore` | Simultaneous mixed state (`Fan=AUTO`, `Green=ON`, `Yellow=OFF`, `Red=OFF`, `Buzzer=OFF`, `OLED=ON`), PIR ignored during Yellow manual OFF, all 8 LED combos (`000`–`111`), `BLINK`/`TEST`/`SEQUENCE`, OLED `page/prev/next/off`, D5 Buzzer `beep1` (`legacy_gpio25_verified=False`), `AUTOMATIC`/`MANUAL`/`MIXED`, `restore-all-auto` | **PASS** | FastAPI Simulation |
| `tests/test_phase30_full.py::test_auth_status_sensor_refresh_and_phase30_voice_commands` | `GET /api/auth/status`, `POST /api/sensors/{dht22,pir,mq135,mq2}/refresh`, 13 Phase 30 voice commands | **PASS** | FastAPI Simulation |
| `pytest -q` (entire repository suite) | Phases 1–30 regression tests | **PASS (99 passed)** | Automated |
| `playwright_p30_qa.mjs` (`1920x1080`, `1366x768`, `390x844`) | Fan display inversion (`Turn ON` -> `status: ON`, green glow, rotor `73.48° -> 224.01°`; `Turn OFF` -> `status: OFF`, red glow), Red `is-red-on` & `is-off-grey`, Green Blink, OLED page 3, Buzzer `Test Beep`, `MIXED` -> `AUTOMATIC` restore, 4 sensor cards | **PASS (0 errors)** | Chrome Headless (Simulation) |
| ESP32 `COM4` Firmware Flash (`jarvis-esp32-v3-phase30`) | `arduino-cli upload -p COM4`, hash verified, boot telemetry identity confirmed | **PASS (`ESP32_UPLOAD=0`)** | Live ESP32 `COM4` |
| Live COM4 Individual + All 8 (`000`–`111`) Tri-LED Serial & Backend Tests | Green ON->OFF, Yellow ON->OFF, Red ON->OFF, `8/8` combinations over COM4 serial AND live REST API, manual persistence across poll ticks, `LED_RED_TEST` 3s restore, `LED_ALL_AUTO` | **PASS (8/8 Serial + 8/8 API)** | Live ESP32 `COM4` + FastAPI |
