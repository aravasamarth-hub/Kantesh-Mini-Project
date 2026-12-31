/*
 * NOVA AI — SmartRoom AI
 * Component Test 10b: Standalone Dual-Pin ADC Diagnostic (GPIO32 & GPIO34)
 *
 * Test Circuit:
 *   ESP32 3.3V -> 10k ohm -> Midpoint -> 10k ohm -> GND
 *   Both GPIO32 and GPIO34 connected to the same midpoint (~1650 mV expected).
 *
 * Rules:
 *   - No pinMode() on analog pins 32 or 34.
 *   - 12-bit resolution, ADC_11db attenuation.
 *   - Does NOT activate any LEDs, relays, buzzers, or other GPIOs.
 */

#include <Arduino.h>

const int PIN_A = 32;
const int PIN_B = 34;
const unsigned long SAMPLE_MS = 1000UL;

unsigned long lastSampleMs = 0;
unsigned long sampleNum = 0;

void setup() {
  Serial.begin(115200);
  delay(400);

  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);

  // Prime both ADC1 channels once before reading
  (void)analogRead(PIN_A);
  (void)analogRead(PIN_B);

  Serial.println();
  Serial.println("==========================================================");
  Serial.println("NOVA AI — 10b Standalone ADC Check (GPIO32 vs GPIO34)");
  Serial.println("==========================================================");
  Serial.println("Config: 12-bit | ADC_11db | No pinMode on GPIO32/GPIO34");
  Serial.println("Expected midpoint for 3.3V 10k/10k divider: ~1650 mV");
  Serial.println("----------------------------------------------------------");
}

void loop() {
  unsigned long now = millis();
  if (sampleNum == 0 || (now - lastSampleMs >= SAMPLE_MS)) {
    lastSampleMs = now;
    sampleNum++;

    int raw32 = analogRead(PIN_A);
    uint32_t mv32 = analogReadMilliVolts(PIN_A);

    int raw34 = analogRead(PIN_B);
    uint32_t mv34 = analogReadMilliVolts(PIN_B);

    Serial.printf("[ADC_CHK #%lu] GPIO32_raw=%4d GPIO32_mV=%4lu | GPIO34_raw=%4d GPIO34_mV=%4lu\n",
                  sampleNum, raw32, (unsigned long)mv32, raw34, (unsigned long)mv34);
  }
}
