# NOVA AI — SmartRoom AI System Architecture

## 1. Layered Offline-First Design
1. **Edge Layer (ESP32-WROOM-32, Day 2)**:
   - Runs standalone local automation (temperature/gas hysteresis, motion lighting timeout, buzzer alert) even when the laptop and internet are off.
   - Exposes local HTTP JSON endpoints (`/api/status`, `/api/control`) over Wi-Fi LAN.
2. **Backend & Automation Layer (Python FastAPI + SQLite)**:
   - Strictly separates `SIMULATION MODE` and `HARDWARE MODE` (never masks missing hardware with fake readings).
   - Validates all incoming sensor values, computes relative MQ gas percentage without fabricating AQI/PM2.5/CO₂/ppm, persists history & alerts to SQLite, and broadcasts live updates via WebSocket (`/ws/live`).
   - Secures device-control endpoints behind local HMAC Bearer/Cookie authentication (`SMARTROOM_AUTH_ENABLED=true`).
3. **Presentation Layer (Glassmorphism PWA Dashboard)**:
   - Works on laptop (`http://localhost:8000`) and smartphone (`http://<LAN-IP>:8000`) on the same Wi-Fi network.
   - Installable Progressive Web App (`manifest.webmanifest`, `sw.js`).
4. **Voice Layer (NOVA AI)**:
   - Multilingual allowlisted command parser (`en`, `kn`, `hi`).
   - Online AI (optional API key) is strictly isolated from direct GPIO control; all hardware actions route through allowlisted intents.
