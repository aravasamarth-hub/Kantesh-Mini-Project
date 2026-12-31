/*
 * JARVIS AI — SmartRoom AI
 * Final Unified CH340 UNO Relay Firmware: 14_uno_combined_controller.ino
 *
 * Target MCU: ATmega328P (Arduino UNO CH340, VID 0x1A86 / PID 0x7523, FQBN arduino:avr:uno)
 * Purpose:
 *   - Configurable relay polarity on D7; configured for ACTIVE_HIGH
 *     (RELAY_ACTIVE_LOW = false => D7=LOW -> OFF, D7=HIGH -> ON).
 *   - Safe boot: D7 pre-driven to RELAY_OFF_LEVEL (LOW) BEFORE pinMode(OUTPUT).
 *   - Configured WITHOUT D2 dry-contact feedback (USE_D2_FEEDBACK = false) for 12V fan isolation;
 *     honestly reports Feedback=COMMANDED_ONLY and Contact=NO_D2_FEEDBACK.
 *   - 10-second communication watchdog: automatically forces D7 to RELAY_OFF_LEVEL (LOW = OFF)
 *     if backend heartbeats stop.
 *   - Commands (115200 baud, newline-terminated):
 *       PING | STATUS | STOP | RELAY_OFF | FAN_OFF | FAN_ON
 */

#include <Arduino.h>
#include <string.h>

const uint8_t PIN_RELAY_IN = 7;          // D7: Relay control pin
const bool RELAY_ACTIVE_LOW = false;     // ACTIVE_HIGH trigger (Phase 30 preserved): LOW = OFF, HIGH = ON
const uint8_t RELAY_ON_LEVEL  = RELAY_ACTIVE_LOW ? LOW  : HIGH;
const uint8_t RELAY_OFF_LEVEL = RELAY_ACTIVE_LOW ? HIGH : LOW;
const bool USE_D2_FEEDBACK = false;      // Disabled for isolated 12V fan operation

const unsigned long WATCHDOG_TIMEOUT_MS = 10000UL;

bool commandedOn = false;
unsigned long lastValidCmdMs = 0;

char rxBuf[48];
uint8_t rxLen = 0;

void printStateLine(const __FlashStringHelper* prefix, const __FlashStringHelper* cmdName) {
  int rawD7 = digitalRead(PIN_RELAY_IN);
  Serial.print(prefix);
  Serial.print(F(" CMD="));
  Serial.print(cmdName);
  Serial.print(F(" | Feedback="));
  Serial.print(USE_D2_FEEDBACK ? F("D2_PIN") : F("COMMANDED_ONLY"));
  Serial.print(F(" | Commanded="));
  Serial.print(commandedOn ? F("ON") : F("OFF"));
  Serial.print(F(" | Polarity="));
  Serial.print(RELAY_ACTIVE_LOW ? F("ACTIVE_LOW") : F("ACTIVE_HIGH"));
  Serial.print(F(" | D7="));
  Serial.print(rawD7 == LOW ? F("LOW") : F("HIGH"));
  Serial.print(F(" | Contact="));
  Serial.print(F("NO_D2_FEEDBACK"));
  Serial.print(F(" | UptimeMs="));
  Serial.println(millis());
}

void setRelaySafe(bool on) {
  commandedOn = on;
  digitalWrite(PIN_RELAY_IN, on ? RELAY_ON_LEVEL : RELAY_OFF_LEVEL);
}

void processCommand(char* cmd) {
  size_t len = strlen(cmd);
  while (len > 0 && (cmd[len - 1] == ' ' || cmd[len - 1] == '\t')) {
    cmd[--len] = '\0';
  }
  char* p = cmd;
  while (*p == ' ' || *p == '\t') p++;
  for (char* q = p; *q; q++) {
    if (*q >= 'a' && *q <= 'z') *q = (char)(*q - 'a' + 'A');
  }
  if (*p == '\0') return;

  unsigned long now = millis();

  if (strcmp(p, "PING") == 0) {
    lastValidCmdMs = now;
    printStateLine(F("[PONG]"), F("PING"));
  } else if (strcmp(p, "STATUS") == 0) {
    lastValidCmdMs = now;
    printStateLine(F("[STATUS]"), F("STATUS"));
  } else if (strcmp(p, "STOP") == 0 || strcmp(p, "RELAY_OFF") == 0 || strcmp(p, "FAN_OFF") == 0) {
    lastValidCmdMs = now;
    setRelaySafe(false);
    printStateLine(F("[ACK]"), strcmp(p, "STOP") == 0 ? F("STOP") : F("FAN_OFF"));
  } else if (strcmp(p, "FAN_ON") == 0) {
    lastValidCmdMs = now;
    setRelaySafe(true);
    printStateLine(F("[ACK]"), F("FAN_ON"));
  } else {
    Serial.print(F("[ERR] Unknown command: "));
    Serial.println(p);
  }
}

void setup() {
  // Mandatory safe startup: drive D7 to RELAY_OFF_LEVEL (LOW for ACTIVE_HIGH) BEFORE OUTPUT
  digitalWrite(PIN_RELAY_IN, RELAY_OFF_LEVEL);
  pinMode(PIN_RELAY_IN, OUTPUT);
  digitalWrite(PIN_RELAY_IN, RELAY_OFF_LEVEL);
  commandedOn = false;

  Serial.begin(115200);
  delay(250);
  lastValidCmdMs = millis();

  Serial.println(F("======================================================================"));
  Serial.println(F("JARVIS AI — Unified UNO D7 Relay Controller (Active-HIGH, No D2)"));
  Serial.println(F("======================================================================"));
  Serial.println(F("Commands: PING | STATUS | STOP | RELAY_OFF | FAN_OFF | FAN_ON"));
  printStateLine(F("[BOOT]"), F("INIT_SAFE_OFF"));
}

void loop() {
  while (Serial.available() > 0) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (rxLen > 0) {
        rxBuf[rxLen] = '\0';
        processCommand(rxBuf);
        rxLen = 0;
      }
    } else if (rxLen < (sizeof(rxBuf) - 1)) {
      rxBuf[rxLen++] = ch;
    }
  }

  unsigned long now = millis();
  // 10-second communication watchdog failsafe
  if (commandedOn && (now - lastValidCmdMs >= WATCHDOG_TIMEOUT_MS)) {
    setRelaySafe(false);
    printStateLine(F("[WATCHDOG_TIMEOUT]"), F("AUTO_RELEASE_10S"));
  }
}
