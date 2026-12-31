/*
 * JARVIS AI — SmartRoom AI
 * Component Test 15: Safe Short-Pulse Buzzer Test on ESP32 D5 (GPIO5)
 *
 * SAFETY NOTES:
 *   - GPIO5 (D5) is a boot strapping pin and 3.3V output (~12-20mA safe limit).
 *   - Confirm a protective series resistor (100-220 ohm) or transistor driver
 *     is in place if the HYDZ 5V two-pin buzzer coil current is unknown.
 *   - Runs ONLY short non-continuous test pulses on command or once after boot,
 *     then forces GPIO5 LOW (0V).
 */

#include <Arduino.h>

const int BUZZER_D5_PIN = 5;  // ESP32 silkscreen D5 = GPIO5

void runActiveTest() {
  Serial.println("[TEST] Active DC 3x 120ms HIGH pulses on D5 (GPIO5)...");
  for (int i = 0; i < 3; i++) {
    digitalWrite(BUZZER_D5_PIN, HIGH);
    delay(120);
    digitalWrite(BUZZER_D5_PIN, LOW);
    delay(220);
  }
  digitalWrite(BUZZER_D5_PIN, LOW);
  Serial.println("[DONE] Active DC pulses finished; GPIO5 LOW.");
}

void runPassiveTest() {
  Serial.println("[TEST] Passive 2kHz 3x 150ms tone pulses on D5 (GPIO5)...");
  for (int i = 0; i < 3; i++) {
    tone(BUZZER_D5_PIN, 2000, 150);
    delay(180);
    noTone(BUZZER_D5_PIN);
    delay(180);
  }
  digitalWrite(BUZZER_D5_PIN, LOW);
  Serial.println("[DONE] Passive tone pulses finished; GPIO5 LOW.");
}

void setup() {
  digitalWrite(BUZZER_D5_PIN, LOW);
  pinMode(BUZZER_D5_PIN, OUTPUT);
  digitalWrite(BUZZER_D5_PIN, LOW);

  Serial.begin(115200);
  delay(500);
  Serial.println("====================================================");
  Serial.println("JARVIS AI — Safe Buzzer Test on D5 (GPIO5)");
  Serial.println("Commands (115200 baud): ACTIVE | PASSIVE | OFF");
  Serial.println("====================================================");

  runActiveTest();
  delay(400);
  runPassiveTest();
}

void loop() {
  if (Serial.available() > 0) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    cmd.toUpperCase();
    if (cmd == "ACTIVE") {
      runActiveTest();
    } else if (cmd == "PASSIVE") {
      runPassiveTest();
    } else if (cmd == "OFF") {
      noTone(BUZZER_D5_PIN);
      digitalWrite(BUZZER_D5_PIN, LOW);
      Serial.println("[OK] GPIO5 forced LOW (OFF).");
    }
  }
}
