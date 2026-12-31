# Hardware Component Inventory & Beginner Identification Guide

> **Important Honesty & Safety Rule:** Because you do not currently have a multimeter and several modules are visually unverified, **do not power or wire unverified power/relay/gas modules until we confirm their exact markings**. You can share clear close-up photos of the front and back of any module and I will verify the exact pin labels for you.

## 1. Your Available Components & Verification Status

| Component | Purpose in SmartRoom-AI | Typical Voltage | Status | What to Verify Physically |
| :--- | :--- | :--- | :--- | :--- |
| **ESP32-WROOM-32 Dev Board** | Main Wi-Fi microcontroller & local automation brain | 5V via USB (3.3V logic GPIO) | Unverified pinout | Check printed labels on both pin rows (some boards have 30 pins, some 38 pins; confirm USB chip: CP2102 vs CH340). |
| **DHT11 / Probable DHT22** | Room temperature & humidity | 3.3V–5V (use **3.3V** on ESP32) | Unverified pin order | Blue case = usually DHT11; white case = usually DHT22. Check PCB pin order (`VCC / DATA / GND` vs `DATA / VCC / GND`). |
| **MQ-Series Gas Sensor (x2)** | Relative uncalibrated gas/smoke indicator | **5V heater**; AO up to **5V** | **Requires 5V→3.3V divider** | Read model stamped on metal mesh/PCB (`MQ-2`, `MQ-135`, etc.). **Never wire 5V AO directly to ESP32 GPIO34.** |
| **PIR Motion Sensor** | Detects room movement | Usually 5V VCC, ~3.3V OUT | Unverified module | Confirm `HC-SR501` or `AM312` markings and `VCC / OUT / GND` order. |
| **Sound / Clap Module** | Detects loud claps to toggle light | 3.3V–5V (use **3.3V** if supported) | Unverified module | Confirm `KY-037` / `KY-038` / LM393 labels and whether `DO` or `AO` is present. |
| **4-Pin I2C OLED Display** | Shows live temp, humidity, gas, fan/light status | 3.3V–5V (use **3.3V**) | **Check VCC/GND order!** | Read the 4 header pins carefully (`GND-VCC-SCL-SDA` vs `VCC-GND-SCL-SDA`). Reversing them damages the OLED. |
| **1-Ch & 2-Ch Relay Modules** | Switches 12V DC fan safely | 5V relay coil; IN trigger varies | Unverified polarity | Check markings (`5V` vs `3.3V`, `JD-VCC` jumper, Active-LOW vs Active-HIGH). |
| **12V DC Cooling Fan** | Room cooling / ventilation | 12V DC | Unverified current | Read sticker on fan hub for Voltage (`12V DC`) and Current (`0.15A`–`0.5A`). |
| **LEDs + Resistors** | Room lighting indicator | ~2.0–3.2V via 220Ω–330Ω | Needs resistor check | Use color-band chart or ask me with a photo to identify 220Ω–330Ω and 10kΩ/20kΩ resistors. |
| **Buzzer** | Audible alert on elevated gas/fault | 3.3V–5V | Active vs Passive | Active buzzer has a sticker/sealed back and `+` mark; passive shows green PCB underside. |
| **Probable LM2596 Buck Converter** | Steps higher DC voltage down | Adjustable! | **DO NOT USE YET** | Without a multimeter, an adjustable buck converter may be set to 12V+ and destroy your ESP32! Leave disconnected for now. |
| **Power Adapters / 9V Battery** | External fan/relay power | Unverified | **Verify label first** | Read output label (`12V DC 1A/2A` center-positive). Do not use 9V battery for Wi-Fi ESP32 or MQ heaters (drains in minutes). |

## 2. Budget & Recommended Additional Items (₹500 Maximum)

You already own almost everything needed! Keep your ₹500 budget reserved ONLY for small safety/usability items if missing:
1. **Verified 12V 1A–2A DC Adapter + Barrel Jack Terminal Adapter** (only if your existing adapter isn't confirmed 12V DC): ~₹150–₹220
2. **Resistor Pack (220Ω, 330Ω, 4.7kΩ, 10kΩ, 20kΩ)** (if your resistor assortment lacks 10kΩ/20kΩ for the MQ 5V→3.3V divider): ~₹40–₹60
3. **Micro-USB / USB-C DATA Cable** (only if your current cable is charge-only): ~₹80–₹120
4. **Optional low-cost Multimeter (DT830D basic digital multimeter)**: ~₹180–₹250 — *strongly recommended* if you have ₹200 left in budget, as it protects your ESP32 from wiring mistakes!

## 3. Photos Requested Before Day 2 Wiring
When you are ready for physical wiring (after Day 1 USB serial test), please share clear close-up photos of:
1. Top of your **ESP32-WROOM-32** showing all pin labels and the small USB chip near the USB port.
2. Top and bottom of the **MQ gas sensors** (showing `VCC/GND/DO/AO` and model name).
3. Top of the **OLED display** (showing the 4 pin labels).
4. Top of your **1-channel / 2-channel relay module** and **power adapter sticker**.
