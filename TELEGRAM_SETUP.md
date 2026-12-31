# JARVIS AI — Telegram Smartphone Notifications Setup Guide

JARVIS delivers **aligned 5-minute IST environmental reports** (e.g., `10:00`, `10:05`, `10:10 IST`) and **immediate emergency alerts** directly to your Android smartphone over Telegram Bot API (`$0`, outbound HTTPS only).

## Security Rules
- Bot tokens & chat IDs live **only in `.env`**.
- Never committed to Git, never printed raw in API responses/logs (`redact_secrets` masks `\d{7,12}:...`).
- **Incoming remote hardware control via Telegram is DISABLED (`inbound_commands_disabled: true`)** so unauthorized users cannot toggle relays remotely.

## One-Time Setup Steps

1. Open Telegram on Android and message **`@BotFather`**.
2. Send `/newbot`, choose a name (e.g., `Kantesh JARVIS Room`) and username ending in `bot`.
3. Copy the HTTP API Token BotFather gives you.
4. Search for your new bot in Telegram and tap **Start** (sends `/start`).
5. Run the local onboarding script in `D:\kantesh mini project\SmartRoom-AI`:
   ```powershell
   .\.venv\Scripts\python.exe scripts\setup_telegram.py
   ```
   - Paste your token when prompted (input is hidden).
   - Select your private chat ID automatically detected from `getUpdates`.
   - Confirm the welcome test message arrives on your phone!
6. Anytime later, double-click **`TEST_TELEGRAM.bat`** or click **Send 5m Report Now** on the JARVIS Voice page.

## Scheduling, Offline Queue & Emergency Policy

- **Aligned 5-Min IST Scheduler:** Deduplicated via SQLite `notification_state.last_report_bucket`, preventing duplicate sends per 5-minute IST window even across server restarts.
- **Offline Queue Recovery:** If internet drops, unsent alerts & missed reports queue in SQLite `notification_queue`. Upon reconnect, JARVIS delivers pending urgent alerts and collapses missed 5-minute reports into **one summary** instead of flooding your phone.
- **Emergency Trigger & Anti-Spam:** Critical temperature (`>= 38.0°C`) or elevated MQ-2/MQ-135 triggers immediate alert -> maximum 1 reminder every `60 s` until acknowledged or cleared -> single **Emergency Cleared** notice on recovery.
