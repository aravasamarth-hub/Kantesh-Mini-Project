/*
 * NOVA AI — SmartRoom AI
 * Component Test 07b: I2C Scanner at 100 kHz (SDA=GPIO21, SCL=GPIO22)
 *
 * Physical Wiring:
 *   GND -> ESP32 GND
 *   VCC -> ESP32 3.3V
 *   SCL -> ESP32 GPIO22
 *   SDA -> ESP32 GPIO21
 *
 * Safety: Does NOT activate any other GPIO components.
 */

#include <Arduino.h>
#include <Wire.h>

const int OLED_SDA = 21;
const int OLED_SCL = 22;

void scanBus() {
  byte foundCount = 0;
  Serial.println("[SCAN] Scanning I2C addresses 0x01..0x7E at 100 kHz...");
  for (byte addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    byte err = Wire.endTransmission();
    if (err == 0) {
      Serial.printf("[FOUND] I2C device at 0x%02X\n", addr);
      foundCount++;
    } else if (err == 4) {
      Serial.printf("[ERR] Unknown I2C bus error at 0x%02X\n", addr);
    }
  }
  Serial.printf("[SCAN_DONE] Total I2C devices found: %u\n", foundCount);
}

void setup() {
  Serial.begin(115200);
  delay(400);
  Wire.begin(OLED_SDA, OLED_SCL);
  Wire.setClock(100000); // 100 kHz standard mode

  Serial.println();
  Serial.println("================================================");
  Serial.println("NOVA AI — OLED I2C Scanner (100 kHz)");
  Serial.println("================================================");
  Serial.printf("Pins: SDA=GPIO%d, SCL=GPIO%d | Clock=100000 Hz\n", OLED_SDA, OLED_SCL);
  scanBus();
}

void loop() {
  delay(3000);
  scanBus();
}
