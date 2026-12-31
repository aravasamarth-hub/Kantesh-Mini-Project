# JARVIS AI — Comprehensive Troubleshooting Guide

See also `JARVIS_TROUBLESHOOTING.md`. Quick fixes for live demos:

- **Dashboard shows ESP32 / UNO Offline:** Verify `COM4` (CP210x) / `COM3` (CH340) in Device Manager. Notice JARVIS stays 100% responsive for voice, laptop automation, and SQLite memory with honest `OFFLINE` / `YELLOW` status.
- **Fan Toggle Blocked (`SAFETY LOCKED`):** Click `Confirm Wiring & Unlock` only after checking 12 V fan adapter polarity (`ALLOW_RELAY_ACTIVATION`).
- **Inverted Relay Check:** `14_uno_combined_controller.ino` and serial bridge polarity match verified relay trigger behavior; never swap dashboard labels blindly.
- **Telegram Routine Paused:** Say `"Resume notifications"` or `POST /api/telegram/resume` (emergency alerts never pause!).
- **Duplicate Instance / Port 8000 Busy:** Run `STOP_JARVIS.bat` or `RESTART_JARVIS.bat`.
- **Restore Backup:** Full snapshot stored at `D:\kantesh mini project\SmartRoom-AI_backup_20261230`.
