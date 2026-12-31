# Hardware Connections & Electrical Safety Notes

## 1. ESP32 DevKit V1 (`COM4`, Silicon Labs CP210x, `115200 baud`)
| Pin | Component | Verification Status & Notes |
|---|---|---|
| `GPIO4` | DHT22 (Temp & Humidity) | Physically verified (`13_nova_esp32_serial_bridge.ino`) |
| `GPIO27` | HC-SR501 PIR Motion Sensor | Physically verified (`INPUT_PULLDOWN`, 60 s warmup) |
| `GPIO21 / GPIO22` | SSD1306 128x64 OLED (`0x3C`) | Physically verified (`100 kHz` I2C) |
| `GPIO32` | MQ-135 Analog (`10k + 10k` divider) | Physically verified ADC1 uncalibrated mV/raw |
| `GPIO5` (`D5_BEEP3`) | HYDZ 5V Active Buzzer | Physically verified loud/clean 3 short beeps; `GPIO25` kept locked `LOW` |
| `GPIO18` / `GPIO23` / `GPIO19` | Green / Yellow / Red LEDs (`220 ohm`) | `GPIO23` verified room LED; `18/23/19` compile-verified in `16_jarvis_v2_triled_mq2_oled.ino` |
| `GPIO34` / `GPIO35` (MQ-2) | Optional MQ-2 Analog (`10k + 10k` divider) | **HARDWARE WARNING:** `GPIO34` measured faulted `165.2 mV` on a `1657 mV` divider in `10b_adc_pin_check.ino`. Software maps optional `MQ-2` to `GPIO35` (`MQ2_ENABLED=false`) until wired & verified. |

> **USB Rail Supply Note:** Both MQ-135 and MQ-2 heaters draw significant current if powered from the ESP32 USB-derived 5V/VIN rail. Monitor brownouts/resets; software cannot physically verify regulator headroom or current draw.

## 2. Arduino UNO (`COM3`, CH340, `115200 baud`)
- `D7`: 12 V Cooling Fan Relay (`10 s` communication watchdog, `30°C ON / 28°C OFF` hysteresis).
- `No D2 feedback`: Backend reports `COMMANDED ON/OFF (No D2 Feedback)` honestly without claiming blade RPM.
- `ALLOW_RELAY_ACTIVATION=false` by default until final 12 V fan adapter wiring is confirmed.
