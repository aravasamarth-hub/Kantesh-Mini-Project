/*
 * NOVA AI — SmartRoom AI
 * Component Test 02: LED Test (Provisional GPIO23)
 *
 * SAFETY:
 *   Always connect an LED in series with a 220-ohm to 330-ohm current-limiting
 *   resistor! Never connect a bare LED directly across GPIO23 and GND.
 *   Verify your ESP32 board has GPIO23 labeled before wiring.
 */

#include <Arduino.h>

const int LED_PIN = 23; // Provisional GPIO23
const unsigned long BLINK_INTERVAL_MS = 1000;
unsigned long lastToggleMs = 0;
bool ledState = false;

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW); // Safe startup state: OFF

  Serial.println("NOVA AI — Component Test 02: LED on GPIO23");
  Serial.println("Verify 220-330 ohm resistor is in series with LED.");
}

void loop() {
  unsigned long now = millis();
  if (now - lastToggleMs >= BLINK_INTERVAL_MS) {
    lastToggleMs = now;
    ledState = !ledState;
    digitalWrite(LED_PIN, ledState ? HIGH : LOW);
    Serial.printf("LED GPIO%d -> %s\n", LED_PIN, ledState ? "ON" : "OFF");
  }
}
