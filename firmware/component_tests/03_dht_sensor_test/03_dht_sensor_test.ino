/*
 * NOVA AI — SmartRoom AI
 * Component Test 03: DHT11 / DHT22 Temperature & Humidity Test (GPIO4)
 *
 * Required Arduino Library: "DHT sensor library" by Adafruit + "Adafruit Unified Sensor"
 *
 * SAFETY:
 *   Check the pin labels on your specific DHT module (VCC, DATA, GND).
 *   Power DHT11/DHT22 from 3.3V on ESP32 so DATA signal stays at 3.3V logic!
 *   (Unverified bare 4-pin sensors may also need a 4.7k-10k pull-up resistor.)
 */

#include <Arduino.h>
#include <DHT.h>

#define DHT_PIN 4
// Change DHT11 to DHT22 once you confirm which sensor is connected:
#define DHT_TYPE DHT11

DHT dht(DHT_PIN, DHT_TYPE);
const unsigned long READ_INTERVAL_MS = 2500;
unsigned long lastReadMs = 0;

void setup() {
  Serial.begin(115200);
  dht.begin();
  Serial.println("NOVA AI — Component Test 03: DHT Sensor on GPIO4");
  Serial.println("Make sure VCC is connected to 3.3V (NOT 5V) on ESP32.");
}

void loop() {
  unsigned long now = millis();
  if (now - lastReadMs >= READ_INTERVAL_MS) {
    lastReadMs = now;
    float humidity = dht.readHumidity();
    float tempC = dht.readTemperature();

    if (isnan(humidity) || isnan(tempC)) {
      Serial.println("[ERROR] Failed to read from DHT sensor! Check wiring, 3.3V power, and DHT_TYPE.");
      return;
    }

    Serial.printf("Temp: %.1f C | Humidity: %.1f %%\n", tempC, humidity);
  }
}
