/*
 * NOVA AI — SmartRoom AI
 * Component Test 08: Relay Dry-Test (GPIO26, NO LOAD CONNECTED)
 *
 * MANDATORY SAFETY:
 *   1. DO NOT connect 12V fan or 230V mains during this dry test!
 *   2. Verify your relay module's logic trigger level (Active-LOW vs Active-HIGH)
 *      and whether VCC requires 5V while IN works reliably with 3.3V GPIO.
 *   3. Listen for the relay click and watch the module indicator LED.
 */

#include <Arduino.h>

const int RELAY_PIN = 26;
// Set true for Active-LOW relays (common on blue opto-isolated modules), false for Active-HIGH:
const bool RELAY_ACTIVE_LOW = true;

void setRelay(bool on) {
  if (RELAY_ACTIVE_LOW) {
    digitalWrite(RELAY_PIN, on ? LOW : HIGH);
  } else {
    digitalWrite(RELAY_PIN, on ? HIGH : LOW);
  }
}

void setup() {
  Serial.begin(115200);
  // Safe startup state: OFF before pinMode OUTPUT if possible
  digitalWrite(RELAY_PIN, RELAY_ACTIVE_LOW ? HIGH : LOW);
  pinMode(RELAY_PIN, OUTPUT);
  setRelay(false);

  Serial.println("NOVA AI — Component Test 08: Relay Dry-Test (GPIO26)");
  Serial.println("SAFETY: Ensure NO fan or external power load is connected to relay terminals!");
}

void loop() {
  Serial.println("Relay -> ON (listen for click)");
  setRelay(true);
  delay(2500);

  Serial.println("Relay -> OFF");
  setRelay(false);
  delay(2500);
}
