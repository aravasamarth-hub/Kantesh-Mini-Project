/*
 * NOVA AI — SmartRoom AI
 * Standalone Component Test 03b: DHT22 Temperature & Humidity Verification
 *
 * Verified Wiring:
 *   - VCC (+) -> ESP32 3V3
 *   - OUT     -> ESP32 GPIO4
 *   - GND (-) -> ESP32 GND
 *
 * Safety:
 *   Does NOT activate any relays, LEDs, buzzers, or other GPIOs.
 */

#include <Arduino.h>
#include <DHT.h>

#define DHT_PIN 4
#define DHT_TYPE DHT22

DHT dht(DHT_PIN, DHT_TYPE);
const unsigned long READ_INTERVAL_MS = 2500;
unsigned long lastReadMs = 0;
unsigned long sampleNum = 0;

void setup() {
  Serial.begin(115200);
  delay(500);
  dht.begin();

  Serial.println();
  Serial.println("====================================================");
  Serial.println("NOVA AI — Standalone DHT22 Sensor Test (GPIO4)");
  Serial.println("====================================================");
  Serial.println("Wiring: VCC->3V3 | OUT->GPIO4 | GND->GND");
  Serial.println("Interval: 2500 ms | Other GPIOs: INACTIVE");
  Serial.println("----------------------------------------------------");
  delay(2000); // Allow DHT22 minimum 2s power-on stabilization
}

void loop() {
  unsigned long now = millis();
  if (sampleNum == 0 || (now - lastReadMs >= READ_INTERVAL_MS)) {
    lastReadMs = now;
    sampleNum++;

    float humidity = dht.readHumidity();
    float tempC = dht.readTemperature();

    if (isnan(humidity) || isnan(tempC)) {
      Serial.printf("[SAMPLE #%lu] t=%lums | STATUS=NAN_FAIL | Temp=NaN | Humidity=NaN (Check OUT->GPIO4, 3V3, GND, or sensor type)\n",
                    sampleNum, now);
      return;
    }

    bool plausible = (tempC >= -40.0f && tempC <= 80.0f && humidity >= 0.0f && humidity <= 100.0f);
    Serial.printf("[SAMPLE #%lu] t=%lums | STATUS=%s | Temp=%.2f C | Humidity=%.2f %%\n",
                  sampleNum,
                  now,
                  plausible ? "OK" : "IMPL_OUT_OF_RANGE",
                  tempC,
                  humidity);
  }
}
