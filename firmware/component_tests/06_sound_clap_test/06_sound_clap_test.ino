/*
 * NOVA AI — SmartRoom AI
 * Component Test 06: Sound / Clap Detection Module Test (GPIO35)
 *
 * SAFETY:
 *   Power sound sensor module from 3.3V if supported (most KY-037/KY-038 work at 3.3V-5V)
 *   so DO/AO stays within ESP32's 3.3V limit!
 */

#include <Arduino.h>

const int SOUND_PIN = 35; // Input-only pin on ESP32
const unsigned long DEBOUNCE_MS = 250;
unsigned long lastClapMs = 0;

void setup() {
  Serial.begin(115200);
  pinMode(SOUND_PIN, INPUT);
  Serial.println("NOVA AI — Component Test 06: Sound / Clap Sensor on GPIO35");
  Serial.println("Adjust module potentiometer slowly until LED triggers only on claps.");
}

void loop() {
  int val = digitalRead(SOUND_PIN);
  unsigned long now = millis();
  if (val == HIGH && (now - lastClapMs >= DEBOUNCE_MS)) {
    lastClapMs = now;
    Serial.printf("[CLAP/SOUND TRIGGER] at %lu ms\n", now);
  }
}
