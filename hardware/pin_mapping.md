# Verified ESP32 & Unified UNO GPIO Pin Mapping

> **Safety Gate:** `ACTUATORS_VERIFIED` remains `false` in `firmware/main/smartroom_esp32/config.h` and `ALLOW_RELAY_ACTIVATION` defaults to `false` in backend settings.

| Signal / Module | Board & Pin | Direction | Logic Voltage | Verification Status & Electrical Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Room LED (+ 220Ω resistor)** | ESP32 `GPIO23` | Output | 3.3V | **Verified working** (Phases 4–9). Never omit series resistor. |
| **OLED Display SDA (0x3C)** | ESP32 `GPIO21` | I2C Data | 3.3V | **Verified SSD1306 128x64 @ 100 kHz**. |
| **OLED Display SCL (0x3C)** | ESP32 `GPIO22` | I2C Clock | 3.3V | **Verified SSD1306 128x64 @ 100 kHz**. |
| **DHT22 Data** | ESP32 `GPIO4` | Bidir Digital | 3.3V | **Verified DHT22** powered from 3.3V rail. |
| **MQ-135 Analog (AO)** | ESP32 `GPIO32` | Input (ADC1) | **3.3V MAX** | **Verified healthy (`1657 mV` divider check)**. Uses `10kΩ + 10kΩ` divider. (`GPIO34` avoided due to isolated ~`165 mV` fault). |
| **HC-SR501 PIR OUT** | ESP32 `GPIO27` | Input (`INPUT_PULLDOWN`) | 3.3V | **Verified working** with 60s warmup + 30s LED auto-off. |
| **Sound / Clap Sensor DO** | ESP32 `GPIO35` | Input-only | 3.3V | Reserved; awaiting standalone 3.3V verification. |
| **Reserved ESP32 Relay / Buzzer** | ESP32 `GPIO26` / `GPIO25` / `GPIO33` | Output | 3.3V | Kept inactive (`ACTUATORS_VERIFIED = false`). |
| **Unified Relay Control (Active-LOW)** | CH340 UNO `D7` | Output | 5V | **Verified `ACTIVE_LOW` (`D7=HIGH` OFF, `D7=LOW` ON)** on `14_uno_combined_controller.ino` (`COM3`). |
| **Dry-Test Contact Sense (Temp)** | CH340 UNO `D2` | `INPUT_PULLUP` | 5V | **Dry-test ONLY (`COM->GND`, `NO->D2`)**. MUST remove before wiring 12V load! |

## ESP32 Pins Intentionally Avoided
- **GPIO6–GPIO11**: Connected to internal SPI flash — crashes ESP32.
- **GPIO0, GPIO2, GPIO12, GPIO15**: Boot strapping pins — keep `GPIO2` unconnected for clean flashing.
- **GPIO34**: Diagnosed reading `165.22 mV` on a `1650 mV` test divider (`10b_adc_pin_check.ino`); moved MQ-135 to verified **`GPIO32`**.
