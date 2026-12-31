# Preliminary System Block Diagram (Unverified Hardware)

> **Status:** Preliminary architecture only. A finalized wire-by-wire schematic will be locked after inspecting close-up photos of your physical ESP32-WROOM-32, MQ modules, OLED header order, relay modules, and 12V adapter.

```text
                       +-----------------------------------+
                       |        USB 5V Data Cable          |
                       |   (Day 1 Serial & Flashing Only)  |
                       +-----------------+-----------------+
                                         |
                                         v
+-------------------+          +-------------------+          +----------------------+
| 4-Pin I2C OLED    |  SDA 21  |                   | GPIO23   | LED + 220-330 ohm    |
| (3.3V power)      |<-------->|                   |--------->| Current-Limit Res.   |
| Verify pin order! |  SCL 22  |                   |          +----------------------+
+-------------------+          |                   |
                               |   ESP32-WROOM-32  | GPIO25   +----------------------+
+-------------------+  GPIO4   |    (3.3V Logic)   |--------->| Buzzer Driver        |
| DHT11 / DHT22     |--------->|                   |          +----------------------+
| (3.3V power)      |          |                   |
+-------------------+          |                   | GPIO26   +----------------------+
                               |                   |--------->| Relay Module IN      |
+-------------------+  GPIO27  |                   |          | (Isolated COM / NO)  |
| PIR Motion        |--------->|                   |          +----------+-----------+
+-------------------+          +---------+---------+                     |
                                         ^                               | 12V DC Loop
+-------------------+  GPIO35            |                               v (Never touches ESP32!)
| Sound / Clap Mod. |--------------------+                    +----------------------+
| (3.3V if support) |                                         | 12V DC Cooling Fan   |
+-------------------+                                         | + Verified 12V PSU   |
                                                              +----------------------+
+-------------------+   5V -> [10k] --+-- [18k/20k] -> GND
| MQ Gas Sensor     |                 |
| (5V Heater)       |---- AO ---------+----> GPIO34 (3.3V MAX ADC1)
+-------------------+
```
