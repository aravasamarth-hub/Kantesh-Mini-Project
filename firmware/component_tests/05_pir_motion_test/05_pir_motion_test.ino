/*
 * NOVA AI — SmartRoom AI
 * Component Test 05: PIR Motion Sensor Test (GPIO27)
 *
 * NOTE:
 *   Standard HC-SR501 PIR modules usually take 5V on VCC (check your module!)
 *   and their internal regulator outputs a 3.3V HIGH pulse on OUT.
 *   Still, verify your specific PIR module output voltage before wiring, or use
 *   a 10k/20k divider if uncertain. Allow 30-60 seconds warm-up after power-on.
 */

#include <Arduino.h>

const int PIR_PIN = 27;
unsigned long lastPrintMs = 0;
int lastState = -1;

void setup() {
  Serial.begin(115200);
  pinMode(PIR_PIN, INPUT);
  Serial.println("NOVA AI — Component Test 05: PIR Motion Sensor on GPIO27");
  Serial.println("Allow 30-60s warm-up time for PIR calibration.");
}

void loop() {
  int state = digitalRead(PIR_PIN);
  unsigned long now = millis();

  if (state != lastState || (now - lastPrintMs >= 3000)) {
    lastState = state;
    lastPrintMs = now;
    Serial.printf("PIR Motion GPIO%d: %s\n", PIR_PIN, state == HIGH ? "MOTION DETECTED" : "CLEAR");
  }
}
