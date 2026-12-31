/*
 * NOVA AI — SmartRoom AI
 * Phase 6 Standalone Dry Test: 11_uno_relay_dry_test.ino (Arduino UNO)
 *
 * Physical Wiring (NO fan or external 12V/230V load connected):
 *   - Relay VCC -> Arduino UNO 5V
 *   - Relay GND -> Arduino UNO GND
 *   - Relay IN  -> Arduino UNO Digital Pin 7
 *
 * Purpose:
 *   Toggle Digital Pin 7 between LOW (0V) and HIGH (5V) every 3 seconds
 *   to determine whether the 1-channel 5V relay module is Active-LOW or Active-HIGH.
 */

#include <Arduino.h>

const int RELAY_IN_PIN = 7;
const unsigned long TOGGLE_INTERVAL_MS = 3000UL;

unsigned long cycleCount = 0;

void setup() {
  pinMode(RELAY_IN_PIN, OUTPUT);
  digitalWrite(RELAY_IN_PIN, HIGH);

  Serial.begin(115200);
  delay(300);

  Serial.println();
  Serial.println("==========================================================");
  Serial.println("NOVA AI — Phase 6: Arduino UNO Relay Dry Test (Pin 7)");
  Serial.println("==========================================================");
  Serial.println("Wiring: VCC->5V | GND->GND | IN->D7 (NO external load!)");
  Serial.println("Observe relay CLICK and LED during LOW vs HIGH:");
  Serial.println("  - Click/LED ON during LOW  => Active-LOW module");
  Serial.println("  - Click/LED ON during HIGH => Active-HIGH module");
  Serial.println("----------------------------------------------------------");
}

void loop() {
  cycleCount++;

  digitalWrite(RELAY_IN_PIN, LOW);
  Serial.print("[CYCLE #");
  Serial.print(cycleCount);
  Serial.println("] D7 = LOW  (0V) -> Observe click / indicator LED for 3s");
  delay(TOGGLE_INTERVAL_MS);

  digitalWrite(RELAY_IN_PIN, HIGH);
  Serial.print("[CYCLE #");
  Serial.print(cycleCount);
  Serial.println("] D7 = HIGH (5V) -> Observe click / indicator LED for 3s");
  delay(TOGGLE_INTERVAL_MS);
}
