# Final College Demonstration Checklist (Phase 28 Ready)

1. **Start & Verify Live Services:** Run [START_JARVIS.bat](START_JARVIS.bat) / [CHECK_JARVIS_STATUS.bat](CHECK_JARVIS_STATUS.bat) -> confirm `health_status: jarvis_running` (`hardware` mode), `voice_healthy: true`, `ESP32 (COM4): Connected`, and `Relay UNO (COM3): Connected` on `http://127.0.0.1:8000` (phone LAN URL shown by `ipconfig`, currently `http://10.104.161.49:8000`).
2. **Unlock Live Fan Control (If Needed After Cold Start):** Click **Unlock Controls** (sign in from `.env`) and unlock the Fan safety toggle once 12 V wiring is inspected (`COM3` feeds `ACTIVE_HIGH` `D7` with `30 °C ON / 28 °C OFF` hysteresis and `10 s` watchdog).
3. **Demonstrate Hardware & 5-Page OLED (~90 s):**
   - Show live `DHT22` (`~31.5 °C`), `MQ-135` uncalibrated ADC/mV (`no fake AQI/ppm`), `PIR` motion auto-light (`30 s`), `5-page OLED` (`1/5 ENV`, `2/5 AIR`, `3/5 MOT`, `4/5 FAN`, `5/5 SYS`), and Tri-LED (`GREEN/YELLOW/RED`).
4. **Demonstrate JARVIS Voice, Ollama & Laptop Speaker Alarm (~90 s):**
   - Say `"Hey Jarvis"` or click **Talk to JARVIS** -> ask `"What is the room temperature?"`, `"Check air quality"`, `"Show fan on OLED"`, `"What is the time?"`, and test `"Test the buzzer"` (Laptop Speaker `winsound` beeps while ESP32 `GPIO25/5` stays safely locked).
5. **Demonstrate Live Telegram & Multi-Location Nodes (~60 s):**
   - Show real `@Sir_Kantesh_bot` reports arriving on your phone (or trigger **Send Report Now** under **More**), and open **Environment** to compare `NODE_01 — Physical Monitoring Station` against isolated `SIM_NODE_01..03`.
