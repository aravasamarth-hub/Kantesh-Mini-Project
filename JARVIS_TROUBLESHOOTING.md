# JARVIS AI — Troubleshooting Guide

## 1. ESP32 (`COM4`) Not Detected or Disconnected
- **Check:** Verify Silicon Labs CP210x (`VID 0x10C4 / PID 0xEA60`) in Windows Device Manager.
- **Note:** JARVIS continues operating locally (voice, laptop tools, SQLite memory, Telegram status) cleanly without crashing or switching to fake simulated data.
- **GPIO34 Warning:** Never wire new analog sensors (e.g. MQ-2) to `GPIO34` on this ESP32 without divider verification — `10b_adc_pin_check.ino` measured faulty `165.2 mV` on `GPIO34`. Use `GPIO32` (MQ-135) or `GPIO35` (configured in `16_jarvis_v2_triled_mq2_oled.ino`).

## 2. Arduino UNO (`COM3`) Relay Shows OFFLINE or LOCKED
- **Verification:** Confirm CH340 USB cable is plugged into UNO `COM3` (`VID 0x1A86`).
- **Safety Lock:** By default `ALLOW_RELAY_ACTIVATION=false` holds `D7` safely OFF. Only unlock after verifying 12 V fan wiring.
- **No D2 Feedback:** Relay reports `COMMANDED ON/OFF (No D2 Feedback)` honestly; never assume physical blade RPM without a tachometer sensor.

## 3. Slow AI Replies or Ollama Unreachable
- Priority 1–4 commands NEVER wait on Ollama (`< 500 ms`).
- If general AI chat returns offline fallback, verify Ollama is listening (`CHECK_JARVIS_STATUS.bat`) or verify free-tier API key in `.env`.

## 4. Telegram Notifications Not Arriving
1. Run `TEST_TELEGRAM.bat` (`scripts/setup_telegram.py --test`).
2. Ensure you sent `/start` to your bot first so BotFather/Telegram allows private messages.
3. Ensure `TELEGRAM_ENABLED=true`, `TELEGRAM_BOT_TOKEN`, and `TELEGRAM_CHAT_ID` are set in `.env`.
4. Check `GET /api/telegram/status` and `GET /api/telegram/logs` for internet outage queuing (`queued_count > 0` flushes automatically when internet restores).

## 5. Microphone Not Triggering Wake Word
- Ensure **Mic Privacy Mode** and **Mic Muted** are OFF in `#sec-voice`.
- Speak clearly within 1–2 m (`"Hey Jarvis"`), or click the animated JARVIS orb directly for instant Push-to-Talk.
