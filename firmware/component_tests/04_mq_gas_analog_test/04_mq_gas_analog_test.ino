/*
 * NOVA AI — SmartRoom AI
 * Component Test 04: MQ-Series Gas Sensor Relative Analog Read (GPIO34)
 *
 * CRITICAL ELECTRICAL SAFETY WARNING:
 *   Most MQ-series breakout modules run their heater on 5V and output
 *   an analog AO voltage up to 5V!
 *   ESP32 GPIO34 is 3.3V MAX (NOT 5V tolerant)!
 *   You MUST place a verified resistive voltage divider between MQ AO and GPIO34
 *   (e.g., 10k ohm from AO to GPIO34, and 18k or 20k ohm from GPIO34 to GND)
 *   so 5.0V scales down to ~3.2V - 3.3V MAX before connecting GPIO34!
 *
 * SCIENTIFIC INTEGRITY:
 *   MQ sensors output RELATIVE uncalibrated analog values (0-4095).
 *   They do NOT measure AQI, PM2.5, CO2, or certified ppm gas concentrations.
 */

#include <Arduino.h>

const int MQ_ADC_PIN = 34; // Input-only ADC1 pin on ESP32
const unsigned long SAMPLE_INTERVAL_MS = 1000;
unsigned long lastSampleMs = 0;

void setup() {
  Serial.begin(115200);
  analogReadResolution(12); // 0 - 4095
  Serial.println("NOVA AI — Component Test 04: MQ Gas Sensor (Relative ADC)");
  Serial.println("WARNING: Verify 5V->3.3V voltage divider on AO before connecting GPIO34!");
}

void loop() {
  unsigned long now = millis();
  if (now - lastSampleMs >= SAMPLE_INTERVAL_MS) {
    lastSampleMs = now;

    // Average 8 quick samples to reduce ADC noise
    long sum = 0;
    for (int i = 0; i < 8; i++) {
      sum += analogRead(MQ_ADC_PIN);
      delay(2);
    }
    int rawAvg = (int)(sum / 8);
    float relativePct = (rawAvg / 4095.0f) * 100.0f;

    Serial.printf("MQ Raw (12-bit): %4d / 4095 | Relative Level: %.1f%% (Uncalibrated)\n",
                  rawAvg, relativePct);
  }
}
