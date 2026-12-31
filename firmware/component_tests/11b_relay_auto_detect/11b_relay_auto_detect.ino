/*
 * NOVA AI — SmartRoom AI
 * Phase 6 Dry-Contact Polarity Auto-Detection: 11b_relay_auto_detect.ino (Arduino UNO)
 *
 * Physical Wiring (NO external load or 12V power):
 *   - Relay VCC -> UNO 5V
 *   - Relay GND -> UNO GND
 *   - Relay IN  -> UNO D7 (OUTPUT)
 *   - Relay COM -> UNO GND
 *   - Relay NO  -> UNO D2 (INPUT_PULLUP; NEVER OUTPUT)
 *   - Relay NC  -> Disconnected
 */

#include <Arduino.h>

const int PIN_FEEDBACK = 2;   // D2: INPUT_PULLUP only
const int PIN_RELAY_IN = 7;   // D7: Relay IN control
const int NUM_CYCLES = 5;
const unsigned long SETTLE_MS = 2000UL;
const int STABLE_SAMPLES = 20;
const unsigned long SAMPLE_GAP_MS = 10UL;

// Returns: 0 = stable LOW (contact closed), 1 = stable HIGH (contact open), -1 = unstable
int readStableFeedback() {
  int lowCount = 0;
  int highCount = 0;
  for (int i = 0; i < STABLE_SAMPLES; i++) {
    int v = digitalRead(PIN_FEEDBACK);
    if (v == LOW) {
      lowCount++;
    } else {
      highCount++;
    }
    delay(SAMPLE_GAP_MS);
  }
  if (lowCount == STABLE_SAMPLES) return 0;
  if (highCount == STABLE_SAMPLES) return 1;
  return -1;
}

void setup() {
  pinMode(PIN_FEEDBACK, INPUT_PULLUP); // Never configure D2 as OUTPUT
  pinMode(PIN_RELAY_IN, OUTPUT);
  digitalWrite(PIN_RELAY_IN, HIGH);

  Serial.begin(115200);
  delay(300);

  Serial.println();
  Serial.println("==========================================================");
  Serial.println("NOVA AI — Phase 6: Relay Dry-Contact Polarity Auto-Detect");
  Serial.println("==========================================================");
  Serial.println("Wiring: IN->D7 | COM->GND | NO->D2 (INPUT_PULLUP) | NC=Open");
  Serial.println("D2=LOW => NO contact CLOSED | D2=HIGH => NO contact OPEN");
  Serial.println("Running 5 verification cycles (2s settle per state)...");
  Serial.println("----------------------------------------------------------");

  int activeLowMatches = 0;
  int activeHighMatches = 0;

  for (int c = 1; c <= NUM_CYCLES; c++) {
    digitalWrite(PIN_RELAY_IN, LOW);
    delay(SETTLE_MS);
    int fbWhenLow = readStableFeedback();

    digitalWrite(PIN_RELAY_IN, HIGH);
    delay(SETTLE_MS);
    int fbWhenHigh = readStableFeedback();

    Serial.print("[CYCLE ");
    Serial.print(c);
    Serial.print("/5] D7=LOW->D2=");
    Serial.print(fbWhenLow == 0 ? "LOW(CLOSED)" : (fbWhenLow == 1 ? "HIGH(OPEN)" : "UNSTABLE"));
    Serial.print(" | D7=HIGH->D2=");
    Serial.println(fbWhenHigh == 0 ? "LOW(CLOSED)" : (fbWhenHigh == 1 ? "HIGH(OPEN)" : "UNSTABLE"));

    if (fbWhenLow == 0 && fbWhenHigh == 1) {
      activeLowMatches++;
    } else if (fbWhenLow == 1 && fbWhenHigh == 0) {
      activeHighMatches++;
    }
  }

  Serial.println("----------------------------------------------------------");
  if (activeLowMatches == NUM_CYCLES && activeHighMatches == 0) {
    digitalWrite(PIN_RELAY_IN, HIGH); // Release relay (Active-LOW OFF = HIGH)
    delay(200);
    int releaseCheck = readStableFeedback();
    Serial.println("[RESULT] POLARITY = ACTIVE_LOW (5/5 cycles agreed)");
    Serial.print("[SAFE_RELEASE] Set D7=HIGH -> D2=");
    Serial.println(releaseCheck == 1 ? "HIGH(OPEN)" : "CHECK_CONTACT");
  } else if (activeHighMatches == NUM_CYCLES && activeLowMatches == 0) {
    digitalWrite(PIN_RELAY_IN, LOW); // Release relay (Active-HIGH OFF = LOW)
    delay(200);
    int releaseCheck = readStableFeedback();
    Serial.println("[RESULT] POLARITY = ACTIVE_HIGH (5/5 cycles agreed)");
    Serial.print("[SAFE_RELEASE] Set D7=LOW -> D2=");
    Serial.println(releaseCheck == 1 ? "HIGH(OPEN)" : "CHECK_CONTACT");
  } else {
    digitalWrite(PIN_RELAY_IN, HIGH);
    Serial.print("[RESULT] INCONCLUSIVE — Check COM/NO/VCC/GND/IN wiring! ");
    Serial.print("(ActiveLowMatches=");
    Serial.print(activeLowMatches);
    Serial.print(", ActiveHighMatches=");
    Serial.print(activeHighMatches);
    Serial.println("/5)");
  }
  Serial.println("[DONE] Switching stopped. Relay released.");
}

void loop() {
  delay(1000);
}
