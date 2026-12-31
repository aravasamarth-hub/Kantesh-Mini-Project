# Known Limitations & Honest System Boundaries

1. **MQ-135 & MQ-2 Uncalibrated Sensors:** Metal-oxide gas sensors on ESP32 ADC provide relative resistance/voltage changes (`0–4095`, `mV`), **never** lab-calibrated CO2 ppm, PM2.5, AQI, or gas identities.
2. **Physical `GPIO34` Hardware Defect on Current ESP32:** Earlier divider check (`10b_adc_pin_check.ino`) measured `165.2 mV` on `GPIO34` against a `1657 mV` divider; `GPIO35` is recommended instead (`MQ2_ENABLED=false` until physically wired).
3. **No D2 Relay Contact Feedback:** UNO `COM3` `D7` relay has no D2/tachometer sensor wired; dashboard/voice report *commanded* fan state only.
4. **USB Power Rail Margin:** Powering both MQ-135 & MQ-2 heaters from the ESP32 USB 5V rail can cause voltage sag; monitor USB resets closely and use dedicated regulated 5V + common GND if brownouts occur.
5. **Offline Kannada STT:** No small offline Vosk Kannada model exists; Kannada voice queries use online browser STT (`kn-IN`) or multilingual text while JARVIS still replies accurately offline in Kannada script.
6. **Live Telegram Token Setup:** Telegram transport & aligned 5-min IST scheduler passed all mocked tests; live smartphone delivery activates after running `scripts/setup_telegram.py` with your `@BotFather` token.
7. **Upgraded ESP32 Firmware (`16_jarvis_v2_triled_mq2_oled.ino`):** Compiled cleanly (`ESP32_COMPILE_EXIT=0`) and kept un-flashed until physical tri-LEDs & MQ-2 divider are connected and confirmed.
