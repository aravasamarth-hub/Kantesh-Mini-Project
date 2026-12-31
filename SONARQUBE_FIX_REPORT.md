# SONARQUBE & EDGE DIAGNOSTICS FIX REPORT — Phase 31 & 32

## 1. `frontend/index.html` & `frontend/css/styles.css`

- **Local Touch Icon:** Added `frontend/assets/apple-touch-icon.png` (`180x180`, `4,376` bytes), linked via `<link rel="apple-touch-icon" sizes="180x180" href="/assets/apple-touch-icon.png" />` in `frontend/index.html` and added to `frontend/manifest.webmanifest`.
- **Inline Style Elimination (16 occurrences -> 0):** Moved all inline `style="..."` attributes out of `frontend/index.html` into semantic rules in `frontend/css/styles.css` (`.emergency-banner`, `.emergency-banner-text`, `.orb-copy`, `.select-compact`, `.btn-row-center`, `.scroll-list-compact`, `.big-state-inline`, `.fan-state-lg`, `.mb-0`, `.mb-4`, `.mb-6`, `.mr-8`).
- **Explicit Button Types & Accessibility:** Added `type="button"` to navigation buttons, fan/light control buttons, and simulation trigger buttons; added `aria-label` to `#quick-voice-input`, `#voice-input`, `#mem-key`, `#mem-val`, `#tg-bot-token-input`, and `<table aria-label="Sensor reading history">`; added `scope="col"` on table headers and `autocomplete="current-password"` on `#login-pass`.
- **Browser Compatibility & WCAG AA Contrast (`S7924`):**
  - Reordered `.glass` in `frontend/css/styles.css` so `-webkit-backdrop-filter` precedes `backdrop-filter`, removed non-standard `autocorrect="off"`, and merged duplicate `@media (max-width: 1024px)` blocks.
  - Updated `.mode-banner.simulation`, `.pill-manual`, `.state-btn.is-on`, `.state-btn.is-off`, `.state-btn.is-silenced`, `.state-btn.is-red-on`, and `.state-btn:disabled` so foreground/background contrast ratios exceed `5.7:1` across dark and light themes.

## 2. `scripts/setup_telegram.py` (`S3776` & `S108`)

- Refactored `read_masked_token` and `main` into `_consume_masked_char`, `_print_telegram_status`, `_run_telegram_test`, `_prompt_telegram_token`, `_select_chat_interactively`, and `_persist_and_verify_telegram` (`<= 7` branches per function).
- Replaced empty loop body (`pass`) inside `read_masked_token` with an explicit break check (`S108`).

## 3. `firmware/component_tests/16_jarvis_v2_triled_mq2_oled/16_jarvis_v2_triled_mq2_oled.ino`

- Replaced constant macros with `namespace jarvis` `constexpr` constants (`uint8_t`, `int8_t`, `uint32_t`, `float`, `const char*`), `std::array<uint8_t, 24>` PROGMEM icons (`cpp:S5945`), scoped `enum class BuzzerMode : uint8_t`, `std::array`, and `static_cast<>()`.
- Eliminated `using namespace jarvis;` (`cpp:S1003`) and moved all mutable firmware state into `struct FirmwareState` via function-local `fw()`, `oled()`, and `dhtSensor()` (`cpp:S5421`).
- Unified MQ-135/MQ-2 sampling into `struct MqChannelState` + `sampleMqChannel(...)`, preserved explicit `TriLedCmdSpec` tokens, and added braces (`cpp:S121`).

## 4. Python Backend & Regression Tests (`routes.py`, `room_controller.py`, `ai_engine.py`, `db.py`, `hardware_tools.py`, `test_phase30_full.py`)

- Fixed `db.py` (`python:S6663` index access via `mr[0]`, removed dead `existing_cols` for `python:S1481`, marked static helpers `@staticmethod` for `python:S2325`, extracted `_INT_DEFAULT_0`/`_DEFAULT_ROOM_NAME`).
- Fixed `routes.py` (`python:S1172` via `dependencies=[Depends(require_auth)]`, `python:S107` via `_VoiceDeps`/`_ClauseCtx`, `python:S3776` sub-registrars, `python:S1192` constants).
- Fixed `room_controller.py` and `hardware_tools.py` (`python:S7503` synchronous device/LED/OLED/buzzer handlers, `python:S3358` flattened ternaries) and `ai_engine.py` (`python:S2325`, `python:S3358`, `_QWEN_MODEL`/`_UTF8`, removed redundant branch).
- Split composite assertions in `tests/test_phase30_full.py` (`python:S9073`).
