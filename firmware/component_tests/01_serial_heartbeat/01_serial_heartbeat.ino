/*
 * NOVA AI — SmartRoom AI
 * Component Test 01: ESP32 Serial Heartbeat & Chip Verification
 *
 * Purpose:
 *   Verify USB data cable, USB-to-Serial driver, COM port upload,
 *   and Serial Monitor communication at 115200 baud.
 *   Does NOT activate any external GPIO loads or relays.
 */

#include <Arduino.h>

const unsigned long HEARTBEAT_INTERVAL_MS = 2000;
unsigned long lastHeartbeatMs = 0;
unsigned long bootCount = 0;

void setup() {
  Serial.begin(115200);
  delay(500);

  Serial.println();
  Serial.println("==========================================");
  Serial.println("NOVA AI — Component Test 01: Serial Check");
  Serial.println("==========================================");
  Serial.printf("Chip Model   : %s\n", ESP.getChipModel());
  Serial.printf("Chip Revision: %d\n", ESP.getChipRevision());
  Serial.printf("CPU Freq MHz : %u\n", ESP.getCpuFreqMHz());
  Serial.printf("Flash Size   : %u bytes\n", ESP.getFlashChipSize());
  Serial.println("Status       : SAFE IDLE (No external loads active)");
  Serial.println("------------------------------------------");
}

void loop() {
  unsigned long now = millis();
  if (now - lastHeartbeatMs >= HEARTBEAT_INTERVAL_MS) {
    lastHeartbeatMs = now;
    bootCount++;
    Serial.printf("[HEARTBEAT #%lu] uptime_ms=%lu | free_heap=%u bytes\n",
                  bootCount, now, ESP.getFreeHeap());
  }
}
