# Hardware Readiness & Live Verification Status (Phase 27–28)

Both controllers are flashed, connected, and verified live in **Hardware Mode** (`COM4` ESP32 + `COM3` Arduino UNO).

## 1. Verified Pin Allocation Map

### ESP32 DevKit V1 (`COM4`, Silicon Labs CP210x `VID=10C4:EA60`, `115200 baud`)
| Pin | Assigned Component | Status | Notes |
|---|---|---|---|
| `GPIO4` | DHT22 (Temperature & Humidity) | **PASS** | `32/32` valid samples (`31.50 – 31.60 °C`, `48.80 – 53.50 % RH`, `0` NaNs) |
| `GPIO27` | HC-SR501 PIR Motion Sensor | **PASS** | `INPUT_PULLDOWN`, `60 s` warmup verified + `30 s` `AUTO OFF` countdown |
| `GPIO21 / GPIO22` | SSD1306 OLED (128x64, `0x3C`) | **PASS** | `100 kHz` I2C, `5` rotating pages + `OLED_AUTO` verified visually & via serial |
| `GPIO32` | MQ-135 Analog (`10k + 10k` divider) | **PASS** | `182 – 203` raw ADC, `299 – 313 mV`, `OK_UNCALIBRATED` (no fake AQI/ppm) |
| `GPIO35` | MQ-2 Combustible Gas/Smoke (`10k + 10k` divider) | **PASS** | `238 – 258` raw ADC (`avg 242.4`), `344 – 359 mV`, `OK_UNCALIBRATED` (`MQ2_ENABLED=true`, `+50` spike alert + `45%` leak interlock) |
| `GPIO18` | Green LED (`220 ohm` series resistor) | **PASS** | Verified visually (`LED_TEST_GREEN` & healthy standby `AUTO`) |
| `GPIO23` | Yellow LED (`220 ohm` series resistor) | **PASS** | Verified visually (`LED_TEST_YELLOW` & PIR `30 s` motion/light indicator) |
| `GPIO19` | Red LED (`220 ohm` series resistor) | **PASS** | Verified visually (`LED_TEST_RED`; emergency indicator) |
| `GPIO25 / GPIO5` | HYDZ 5V Active Buzzer (`D5`) | **PASS (`D5`)** | Verified live on `GPIO5` (`D5_BEEP3`, `D5_BEEP4`, `D5_ON`, `D5_OFF`); `GPIO25` kept locked (`BUZZER_GPIO_VERIFIED=false`); Laptop `winsound` muted in hardware mode |

### Arduino UNO (`COM3` / `COM6`, CH340 `VID=1A86:7523`, `115200 baud`)
- `D7`: Active-HIGH Fan relay (`Polarity=ACTIVE_HIGH`, safe boot `D7=LOW`, `10 s` watchdog fed every `2 s`, `60 s` minimum anti-chatter runtime, `No D2 feedback`). Verified live on **`COM6`** (`32.3 – 32.4 °C >= 30.0 °C` -> `TEMP_HIGH_ON`, `fan_on=true`).
- Cold-boot default in `.env` preserves `ALLOW_RELAY_ACTIVATION=false`; unlock dynamically in-session after inspecting 12 V wiring.

## 2. Flashed Firmware Versions
- ESP32 (`COM4`): [16_jarvis_v2_triled_mq2_oled.ino](firmware/component_tests/16_jarvis_v2_triled_mq2_oled/16_jarvis_v2_triled_mq2_oled.ino) (`jarvis-esp32-v2-phase27`, `360,448 B`, hash verified).
- Arduino UNO (`COM3`): [14_uno_combined_controller.ino](firmware/component_tests/14_uno_combined_controller/14_uno_combined_controller.ino) (`3,672 B`, `ACTIVE_HIGH`, `Commanded=OFF` on boot).
