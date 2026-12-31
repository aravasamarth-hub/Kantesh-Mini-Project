/*
 * NOVA AI — SmartRoom AI
 * Component Test 09: Buzzer Test (GPIO25)
 *
 * NOTE:
 *   Check whether your buzzer is ACTIVE (beeps when DC HIGH applied) or
 *   PASSIVE (needs tone/PWM frequency). Use a transistor driver or current-limiting
 *   resistor if it draws >20mA.
 */

#include <Arduino.h>

const int BUZZER_PIN = 25;

void setup() {
  Serial.begin(115200);
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, LOW); // Safe startup OFF
  Serial.println("NOVA AI — Component Test 09: Buzzer Test on GPIO25");
}

void loop() {
  Serial.println("Buzzer short beep...");
  // Works for active buzzer; for passive buzzer use tone(BUZZER_PIN, 2000, 150)
  digitalWrite(BUZZER_PIN, HIGH);
  delay(150);
  digitalWrite(BUZZER_PIN, LOW);
  delay(3000);
}
