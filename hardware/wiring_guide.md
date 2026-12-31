# Beginner Step-by-Step Hardware Wiring & Safety Guide

## Mandatory Safety Rules (Read Before Touching Any Wire)
1. **NEVER connect 230V AC household mains electricity** to any relay, breadboard, or jumper wire.
2. **NEVER connect the 12V DC fan directly to an ESP32 pin or Arduino UNO pin.**
3. **NEVER connect a 5V sensor output (like MQ-135 AO) directly to a 3.3V ESP32 GPIO.**
4. **ALWAYS unplug USB and external power** before inserting, removing, or moving any jumper wire.
5. **DO NOT use the adjustable LM2596 buck converter** without measuring its output voltage first.

---

## Verified ESP32 Sensor & Lighting Wiring (`COM4` CP210x)
1. **OLED SSD1306 (`0x3C` @ `100 kHz`):** `VCC -> 3V3`, `GND -> GND`, `SDA -> GPIO21`, `SCL -> GPIO22`.
2. **DHT22 Sensor:** `VCC -> 3V3`, `OUT -> GPIO4`, `GND -> GND`.
3. **HC-SR501 PIR:** `VCC -> 5V/VIN` (board regulator as wired & verified), `OUT -> GPIO27` (`INPUT_PULLDOWN`), `GND -> GND`.
4. **External Room LED:** `GPIO23 -> 220Ω resistor -> LED (+) -> LED (-) -> GND`.
5. **MQ-135 via `10kΩ + 10kΩ` Voltage Divider (Routed to `GPIO32`):**
```text
UNO 5V  -----------------> MQ-135 VCC (dedicated 5V rail)
UNO GND -------+---------> MQ-135 GND  &  ESP32 GND (mandatory common ground)
               |
MQ-135 AO ---[ 10k ohm ]---+---> ESP32 GPIO32 (max ~2.5V, GPIO34 avoided)
                           |
                      [ 10k ohm ]
                           |
                          GND
```

---

## Unified CH340 Arduino UNO (`COM3`, `14_uno_combined_controller.ino`)

### Mode A: Safe Relay Dry-Contact Test ONLY (No 12V Power / No Fan)
- `UNO 5V  -> Relay VCC` (use separate `5V`/`GND` header path from MQ-135 rail so coil spikes stay isolated)
- `UNO GND -> Relay GND`
- `UNO D7  -> Relay IN` (`ACTIVE_LOW`: `D7=HIGH` is OFF, `D7=LOW` is ON)
- `Relay COM -> UNO GND` (Dry test feedback ONLY)
- `Relay NO  -> UNO D2` (`INPUT_PULLUP` feedback; `LOW` = CLOSED, `HIGH` = OPEN)

### Mode B: CRITICAL Changes Required BEFORE Ever Connecting a 12V Fan
1. **DISCONNECT** `Relay COM -> UNO GND` and `Relay NO -> UNO D2` completely first! Leaving `D2` wired to `NO` while switching `+12V` injects `12V` into `5V`-max pin `D2` and destroys the UNO.
2. Wire ONLY the isolated **12V DC fan loop** across `COM` and `NO` (`Adapter +12V -> Relay COM`, `Relay NO -> Fan +`, `Fan - -> Adapter -12V`), with a **`1N4007` flyback diode** across the fan (`cathode band -> Fan +`, `anode -> Fan -`).
3. Verify `12V` adapter voltage/polarity before powering on and explicitly approve enabling relay control.
