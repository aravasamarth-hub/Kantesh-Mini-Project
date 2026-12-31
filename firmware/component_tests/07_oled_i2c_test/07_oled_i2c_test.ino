/*
 * NOVA AI — SmartRoom AI
 * Component Test 07: I2C OLED Display & Bus Scanner (SDA=GPIO21, SCL=GPIO22)
 *
 * Purpose:
 *   Scans the I2C bus to verify the 4-pin OLED display wiring and discover its
 *   actual I2C address (typically 0x3C or 0x3D) BEFORE loading full graphics libraries.
 *
 * SAFETY:
 *   Confirm pin order on your OLED! Some modules are GND-VCC-SCL-SDA,
 *   while others are VCC-GND-SCL-SDA. Reversing VCC and GND can damage the OLED!
 *   Power the 4-pin OLED from 3.3V.
 */

#include <Arduino.h>
#include <Wire.h>

const int OLED_SDA = 21;
const int OLED_SCL = 22;

void setup() {
  Serial.begin(115200);
  Wire.begin(OLED_SDA, OLED_SCL);
  Serial.println("NOVA AI — Component Test 07: I2C OLED Bus Scanner");
  Serial.printf("Scanning I2C on SDA=GPIO%d, SCL=GPIO%d...\n", OLED_SDA, OLED_SCL);
}

void loop() {
  byte foundCount = 0;
  for (byte addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    byte error = Wire.endTransmission();
    if (error == 0) {
      Serial.printf("[FOUND] I2C device at address 0x%02X\n", addr);
      foundCount++;
    }
  }
  if (foundCount == 0) {
    Serial.println("[NONE] No I2C devices found. Check SDA/SCL and 3.3V/GND pin order!");
  }
  delay(3000);
}
