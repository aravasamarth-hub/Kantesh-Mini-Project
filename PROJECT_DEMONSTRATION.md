# College Engineering Project Demonstration Script

**Project Title:** Multi-Location IoT Air Quality Monitoring Network & Local JARVIS AI  
**Dashboard URL:** `http://127.0.0.1:8000` (Mobile same-Wi-Fi: laptop LAN IP `:8000`)

## Suggested 5-Minute Live Demo Flow
1. **Architecture & Safety (~1 min):** Open Tab `8. Circuit Guide` & Tab `2. Room Controls`. Explain CP210x ESP32 (`COM4`) + CH340 UNO (`COM3`), safety interlock (`ALLOW_RELAY_ACTIVATION`), anti-spark MQ-2 interlock, and honest uncalibrated MQ-135/MQ-2 telemetry (no fake AQI).
2. **Wake Word & Fast Local Priority Commands (~1 min):** Open Tab `4. JARVIS Voice`. Click or say `"Hey Jarvis"` -> observe 600 s active countdown -> say `"Turn on the light and tell me the room temperature"` (demonstrates compound Priority 2 + Priority 3 routing `<100 ms`).
3. **Negation & Laptop Productivity (~1 min):** Say `"Do not turn on the fan"` (blocked cleanly!) -> ask `"What is my RAM usage?"` / `"Remember my preferred temperature is 26 degrees"` / `"What do you remember about me?"`.
4. **LED Indicators & Emergency Simulation (~1 min):** Switch briefly to **Simulation Mode** -> click **Simulate Gas Spike** -> observe `RED` emergency LED state, Laptop Speaker alarm (`Silence Buzzer` button), Emergency Pill + Telegram alert preview.
5. **Telegram Report & Offline Resilience (~1 min):** Switch back to **Hardware Mode** -> unplug ESP32 briefly to show JARVIS continues functioning locally with honest `YELLOW` (`HW OFFLINE`) orb instead of faking readings, then click **Send 5m Report Now** / run `TEST_TELEGRAM.bat`.
