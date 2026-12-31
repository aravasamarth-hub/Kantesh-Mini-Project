/*
 * NOVA AI — SmartRoom AI
 * Phase 7 Standalone Dry-Contact Controller: 12_uno_fan_controller_test.ino (Arduino UNO)
 *
 * Verified Relay Polarity: ACTIVE_LOW (5/5 cycles verified in Phase 6)
 *
 * Hardware Wiring (DRY-CONTACT TEST ONLY — NO fan or 12V power):
 *   - Relay VCC -> UNO 5V
 *   - Relay GND -> UNO GND
 *   - Relay IN  -> UNO D7 (pre-initialized HIGH before OUTPUT => OFF)
 *   - Relay COM -> UNO GND
 *   - Relay NO  -> UNO D2 (INPUT_PULLUP feedback)
 *
 * Serial Protocol (115200 baud, newline-terminated):
 *   - FAN_ON  : Energizes relay (D7=LOW) and verifies D2==LOW (CLOSED)
 *   - FAN_OFF : Releases relay (D7=HIGH) and verifies D2==HIGH (OPEN)
 *   - STATUS  : Reports commanded state and measured D2 contact state
 *   - Failsafe: Releases relay automatically if >10s pass with no valid command
 */

#include <Arduino.h>

const int PIN_FEEDBACK = 2;   // D2: INPUT_PULLUP only
const int PIN_RELAY_IN = 7;   // D7: ACTIVE_LOW relay control
const unsigned long CMD_TIMEOUT_MS = 10000UL;
const unsigned long CONTACT_SETTLE_MS = 50UL;

bool commandedOn = false;
unsigned long lastValidCmdMs = 0;
String rxBuffer = "";

const char* readContactState(int &rawD2) {
  rawD2 = digitalRead(PIN_FEEDBACK);
  return (rawD2 == LOW) ? "CLOSED" : "OPEN";
}

void applyRelay(bool on) {
  commandedOn = on;
  digitalWrite(PIN_RELAY_IN, on ? LOW : HIGH); // ACTIVE_LOW
  delay(CONTACT_SETTLE_MS);
}

void printStateReport(const char* prefix, const char* cmdLabel) {
  int rawD2 = HIGH;
  const char* contact = readContactState(rawD2);
  Serial.print(prefix);
  Serial.print(" CMD=");
  Serial.print(cmdLabel);
  Serial.print(" | Commanded=");
  Serial.print(commandedOn ? "ON" : "OFF");
  Serial.print(" | D7=");
  Serial.print(commandedOn ? "LOW" : "HIGH");
  Serial.print(" | D2=");
  Serial.print(rawD2 == LOW ? "LOW" : "HIGH");
  Serial.print(" | Contact=");
  Serial.println(contact);
}

void handleLine(String line) {
  line.trim();
  line.toUpperCase();
  if (line.length() == 0) return;

  if (line == "FAN_ON") {
    lastValidCmdMs = millis();
    applyRelay(true);
    printStateReport("[ACK]", "FAN_ON");
  } else if (line == "FAN_OFF") {
    lastValidCmdMs = millis();
    applyRelay(false);
    printStateReport("[ACK]", "FAN_OFF");
  } else if (line == "STATUS") {
    lastValidCmdMs = millis();
    printStateReport("[STATUS]", "STATUS");
  } else {
    Serial.print("[ERR] Unknown command: ");
    Serial.println(line);
  }
}

void setup() {
  // Safe startup: set D7 HIGH (ACTIVE_LOW OFF) BEFORE configuring OUTPUT
  digitalWrite(PIN_RELAY_IN, HIGH);
  pinMode(PIN_RELAY_IN, OUTPUT);
  digitalWrite(PIN_RELAY_IN, HIGH);

  pinMode(PIN_FEEDBACK, INPUT_PULLUP);
  commandedOn = false;

  Serial.begin(115200);
  delay(300);

  lastValidCmdMs = millis();
  Serial.println("==============================================================");
  Serial.println("NOVA AI — Phase 7: UNO Dry-Contact Fan Controller (COM5)");
  Serial.println("==============================================================");
  Serial.println("Commands: FAN_ON | FAN_OFF | STATUS | Failsafe Timeout: 10000ms");
  printStateReport("[BOOT]", "INIT_SAFE_OFF");
}

void loop() {
  while (Serial.available() > 0) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (rxBuffer.length() > 0) {
        handleLine(rxBuffer);
        rxBuffer = "";
      }
    } else if (rxBuffer.length() < 64) {
      rxBuffer += ch;
    }
  }

  unsigned long now = millis();
  if (commandedOn && (now - lastValidCmdMs >= CMD_TIMEOUT_MS)) {
    applyRelay(false);
    printStateReport("[WATCHDOG_TIMEOUT]", "AUTO_RELEASE_10S");
  }
}
