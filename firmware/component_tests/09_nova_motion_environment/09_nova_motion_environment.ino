/*
 * NOVA AI — SmartRoom AI
 * Phase 4 Standalone Integration: 09_nova_motion_environment.ino
 *
 * Hardware Configuration:
 *   - ESP32 DevKit V1 (115200 baud)
 *   - DHT22: DATA -> GPIO4 (VCC -> 3V3, GND -> GND)
 *   - OLED SSD1306 128x64 (0x3C): SDA -> GPIO21, SCL -> GPIO22 (100 kHz)
 *   - HC-SR501 PIR: OUT -> GPIO27 (INPUT_PULLDOWN)
 *   - External LED: GPIO23 + 220 ohm series resistor (Active HIGH, init OFF)
 *
 * Safety:
 *   - Only GPIO23 (external test LED) is driven as an actuator.
 *   - Relay, fan, gas sensors, and buzzer are NOT activated.
 *   - Never generates simulated sensor values on failure.
 */

#include <Arduino.h>
#include <Wire.h>
#include <DHT.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

#define SCREEN_WIDTH      128
#define SCREEN_HEIGHT     64
#define OLED_RESET        -1
#define OLED_ADDR         0x3C
#define OLED_SDA          21
#define OLED_SCL          22
#define I2C_FREQ_HZ       100000UL

#define DHT_PIN           4
#define DHT_TYPE          DHT22
#define PIR_PIN           27
#define LED_PIN           23

#define DHT_INTERVAL_MS       2500UL
#define PIR_WARMUP_MS         60000UL
#define LIGHT_AUTO_OFF_MS     30000UL
#define SERIAL_LOG_MS         1000UL
#define STUCK_HIGH_WARN_MS    45000UL
#define STUCK_LOW_WARN_MS     55000UL

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);
DHT dht(DHT_PIN, DHT_TYPE);

// 12x12 Monochrome Icons (MSB first, 2 bytes per row)
static const unsigned char PROGMEM ICON_THERM_12x12[] = {
  0x0C, 0x00,
  0x12, 0x00,
  0x12, 0x00,
  0x16, 0x00,
  0x16, 0x00,
  0x16, 0x00,
  0x29, 0x00,
  0x4D, 0x80,
  0x4D, 0x80,
  0x40, 0x80,
  0x3F, 0x00,
  0x00, 0x00
};

static const unsigned char PROGMEM ICON_DROP_12x12[] = {
  0x04, 0x00,
  0x0E, 0x00,
  0x0E, 0x00,
  0x1F, 0x00,
  0x3F, 0x80,
  0x3B, 0x80,
  0x73, 0xC0,
  0x73, 0xC0,
  0x7F, 0xC0,
  0x3F, 0x80,
  0x1F, 0x00,
  0x00, 0x00
};

static const unsigned char PROGMEM ICON_MOTION_12x12[] = {
  0x0C, 0x00,
  0x0C, 0x00,
  0x00, 0x00,
  0x3F, 0x00,
  0x4C, 0x80,
  0x0C, 0x00,
  0x1E, 0x00,
  0x12, 0x00,
  0x21, 0x00,
  0x40, 0x80,
  0x00, 0x00,
  0x00, 0x00
};

static const unsigned char PROGMEM ICON_BULB_ON_12x12[] = {
  0x1E, 0x00,
  0x3F, 0x00,
  0x7F, 0x80,
  0x7F, 0x80,
  0x7F, 0x80,
  0x3F, 0x00,
  0x1E, 0x00,
  0x1E, 0x00,
  0x0C, 0x00,
  0x00, 0x00,
  0x00, 0x00,
  0x00, 0x00
};

static const unsigned char PROGMEM ICON_BULB_OFF_12x12[] = {
  0x1E, 0x00,
  0x21, 0x00,
  0x40, 0x80,
  0x40, 0x80,
  0x40, 0x80,
  0x21, 0x00,
  0x1E, 0x00,
  0x12, 0x00,
  0x0C, 0x00,
  0x00, 0x00,
  0x00, 0x00,
  0x00, 0x00
};

bool oledOk = false;

// Sensor & Actuator State
float tempC = NAN;
float humPct = NAN;
bool dhtValid = false;

int pirRaw = LOW;
int prevPirRaw = -1;
bool pirReady = false;
bool ledOn = false;
bool offTimerActive = false;

unsigned long warmupStartMs = 0;
unsigned long lastDhtMs = 0;
unsigned long lastSerialMs = 0;
unsigned long offTimerStartMs = 0;
unsigned long pirStateSinceMs = 0;
bool stuckHighReported = false;
bool stuckLowReported = false;

// Track rendered state to update OLED only when changed (prevents flicker)
long lastShownWarmupSec = -1;
long lastShownCountdownSec = -1;
bool lastShownPirReady = false;
int lastShownPirRaw = -1;
bool lastShownLed = false;
float lastShownTemp = -999.0f;
float lastShownHum = -999.0f;
bool lastShownDhtValid = false;

void setLed(bool on) {
  ledOn = on;
  digitalWrite(LED_PIN, on ? HIGH : LOW);
}

void playStartupAnimation() {
  if (!oledOk) return;
  const int steps = 30; // 3 seconds
  for (int i = 0; i <= steps; i++) {
    int pct = (i * 100) / steps;
    display.clearDisplay();
    display.drawRoundRect(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, 6, SSD1306_WHITE);

    int radius = 5 + (i % 4);
    display.drawCircle(20, 21, radius, SSD1306_WHITE);
    display.fillCircle(20, 21, 3, SSD1306_WHITE);

    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(2);
    display.setCursor(36, 13);
    display.print("NOVA AI");

    display.setTextSize(1);
    display.setCursor(16, 33);
    display.print("Motion + Env Boot");

    int barX = 14, barY = 47, barW = 100, barH = 10;
    display.drawRoundRect(barX, barY, barW, barH, 3, SSD1306_WHITE);
    int fillW = ((barW - 4) * pct) / 100;
    if (fillW > 0) {
      display.fillRect(barX + 2, barY + 2, fillW, barH - 4, SSD1306_WHITE);
    }
    display.display();
    delay(100);
  }
}

void renderOled(long warmupRemSec, long countdownRemSec) {
  if (!oledOk) return;

  bool changed = (warmupRemSec != lastShownWarmupSec) ||
                 (countdownRemSec != lastShownCountdownSec) ||
                 (pirReady != lastShownPirReady) ||
                 (pirRaw != lastShownPirRaw) ||
                 (ledOn != lastShownLed) ||
                 (dhtValid != lastShownDhtValid) ||
                 (dhtValid && (fabsf(tempC - lastShownTemp) >= 0.05f || fabsf(humPct - lastShownHum) >= 0.05f));

  if (!changed) return;

  lastShownWarmupSec = warmupRemSec;
  lastShownCountdownSec = countdownRemSec;
  lastShownPirReady = pirReady;
  lastShownPirRaw = pirRaw;
  lastShownLed = ledOn;
  lastShownDhtValid = dhtValid;
  lastShownTemp = tempC;
  lastShownHum = humPct;

  display.clearDisplay();

  // Header bar (y=0..12)
  display.fillRoundRect(0, 0, SCREEN_WIDTH, 13, 3, SSD1306_WHITE);
  display.setTextColor(SSD1306_BLACK);
  display.setTextSize(1);
  display.setCursor(5, 3);
  display.print("NOVA AI");
  display.setCursor(74, 3);
  if (!pirReady) {
    display.printf("WARM %2lds", warmupRemSec);
  } else {
    display.print("PIR READY");
  }

  display.setTextColor(SSD1306_WHITE);

  // Zone A (y=16..28): Temperature & Humidity
  display.drawBitmap(2, 16, ICON_THERM_12x12, 12, 12, SSD1306_WHITE);
  display.setTextSize(1);
  if (dhtValid) {
    display.setCursor(16, 18);
    display.printf("%.1f", tempC);
    int degX = display.getCursorX() + 2;
    display.drawCircle(degX, 19, 1, SSD1306_WHITE);
    display.setCursor(degX + 4, 18);
    display.print("C");
  } else {
    display.setCursor(16, 18);
    display.print("T:ERR");
  }

  display.drawLine(63, 15, 63, 29, SSD1306_WHITE);

  display.drawBitmap(67, 16, ICON_DROP_12x12, 12, 12, SSD1306_WHITE);
  display.setCursor(81, 18);
  if (dhtValid) {
    display.printf("%.1f%%", humPct);
  } else {
    display.print("H:ERR");
  }

  // Divider (y=31)
  display.drawLine(2, 31, 125, 31, SSD1306_WHITE);

  // Zone B (y=34..45): Motion Status
  display.drawBitmap(2, 34, ICON_MOTION_12x12, 12, 12, SSD1306_WHITE);
  display.setCursor(17, 36);
  if (!pirReady) {
    display.printf("PIR WARMUP: %lds", warmupRemSec);
  } else if (pirRaw == HIGH) {
    display.print("MOTION DETECTED");
  } else {
    display.print("NO MOTION");
  }

  // Divider (y=48)
  display.drawLine(2, 48, 125, 48, SSD1306_WHITE);

  // Zone C (y=51..62): Light Status & Countdown
  display.drawBitmap(2, 51, ledOn ? ICON_BULB_ON_12x12 : ICON_BULB_OFF_12x12, 12, 12, SSD1306_WHITE);
  display.setCursor(17, 53);
  display.print(ledOn ? "LIGHT: ON" : "LIGHT: OFF");

  display.setCursor(82, 53);
  if (!pirReady) {
    display.print("HOLD");
  } else if (pirRaw == HIGH && ledOn) {
    display.print("ACTIVE");
  } else if (ledOn && offTimerActive) {
    display.printf("OFF %2lds", countdownRemSec);
  } else {
    display.print("IDLE");
  }

  display.display();
}

void readDhtNonBlocking(unsigned long now) {
  if (lastDhtMs != 0 && (now - lastDhtMs < DHT_INTERVAL_MS)) {
    return;
  }
  lastDhtMs = now;

  float t = dht.readTemperature();
  float h = dht.readHumidity();
  if (isnan(t) || isnan(h) || t < -40.0f || t > 80.0f || h < 0.0f || h > 100.0f) {
    dhtValid = false;
    tempC = NAN;
    humPct = NAN;
  } else {
    dhtValid = true;
    tempC = t;
    humPct = h;
  }
}

void setup() {
  // Safe startup: LED strictly OFF before OUTPUT mode
  digitalWrite(LED_PIN, LOW);
  pinMode(LED_PIN, OUTPUT);
  setLed(false);

  pinMode(PIR_PIN, INPUT_PULLDOWN);

  Serial.begin(115200);
  delay(400);

  Wire.begin(OLED_SDA, OLED_SCL);
  Wire.setClock(I2C_FREQ_HZ);

  Serial.println();
  Serial.println("==========================================================");
  Serial.println("NOVA AI — Phase 4: Motion + Environment (PIR + LED + OLED)");
  Serial.println("==========================================================");
  Serial.println("Pins: DHT22=GPIO4 | OLED=0x3C(21,22) | PIR=GPIO27 | LED=GPIO23");
  Serial.println("PIR Warm-up: 60s (motion ignored) | Auto-Off Timer: 30s");
  Serial.println("----------------------------------------------------------");

  if (!display.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR, true, false)) {
    oledOk = false;
    Serial.println("[WARN] OLED SSD1306 init failed at 0x3C");
  } else {
    Wire.setClock(I2C_FREQ_HZ);
    oledOk = true;
    Serial.println("[OK] OLED SSD1306 128x64 ready at 0x3C (100 kHz)");
  }

  dht.begin();
  playStartupAnimation();

  unsigned long now = millis();
  warmupStartMs = now;
  pirStateSinceMs = now;
  lastDhtMs = 0;
  lastSerialMs = 0;
}

void loop() {
  unsigned long now = millis();

  // 1. Always read DHT22 non-blocking every 2.5s (even during PIR warm-up)
  readDhtNonBlocking(now);

  // 2. Read PIR raw pin continuously
  pirRaw = digitalRead(PIR_PIN);

  // 3. Check 60-second PIR stabilization
  long warmupRemSec = 0;
  if (!pirReady) {
    unsigned long elapsed = now - warmupStartMs;
    if (elapsed >= PIR_WARMUP_MS) {
      pirReady = true;
      pirStateSinceMs = now;
      prevPirRaw = pirRaw;
      Serial.println("[PIR_READY] 60s warm-up complete. Motion detection is now ACTIVE.");
    } else {
      warmupRemSec = (long)((PIR_WARMUP_MS - elapsed + 999UL) / 1000UL);
      setLed(false); // Ignore motion during warm-up
      offTimerActive = false;
    }
  }

  // 4. Motion detection & 30-second auto-off state machine (post warm-up)
  long countdownRemSec = 0;
  if (pirReady) {
    if (pirRaw != prevPirRaw) {
      prevPirRaw = pirRaw;
      pirStateSinceMs = now;
      stuckHighReported = false;
      stuckLowReported = false;
      Serial.printf("[PIR_EDGE] GPIO27 -> %s at %lums\n", pirRaw == HIGH ? "HIGH (MOTION)" : "LOW (STILL)", now);
    }

    if (pirRaw == HIGH) {
      if (!ledOn) {
        setLed(true);
        Serial.println("[LED_ACTION] Motion detected -> LED turned ON immediately");
      }
      if (offTimerActive) {
        offTimerActive = false;
        Serial.println("[TIMER_RESET] Motion returned -> 30s auto-off timer reset");
      }
    } else {
      // PIR is LOW
      if (ledOn && !offTimerActive) {
        offTimerActive = true;
        offTimerStartMs = now;
        Serial.println("[TIMER_START] PIR LOW -> 30s automatic-off countdown started");
      }
      if (ledOn && offTimerActive) {
        unsigned long lowElapsed = now - offTimerStartMs;
        if (lowElapsed >= LIGHT_AUTO_OFF_MS) {
          offTimerActive = false;
          setLed(false);
          Serial.println("[LED_ACTION] 30s continuous LOW -> LED turned OFF automatically");
        } else {
          countdownRemSec = (long)((LIGHT_AUTO_OFF_MS - lowElapsed + 999UL) / 1000UL);
        }
      }
    }

    // 5. Stuck HIGH / LOW diagnostics (informational; does not assume sensor failure)
    unsigned long stateDur = now - pirStateSinceMs;
    if (pirRaw == HIGH && !stuckHighReported && stateDur >= STUCK_HIGH_WARN_MS) {
      stuckHighReported = true;
      Serial.printf("[DIAG] PIR continuously HIGH for %lus (possible sensitivity/time-delay pot or continuous motion — verify HC-SR501 settings)\n",
                    stateDur / 1000UL);
    }
    if (pirRaw == LOW && !stuckLowReported && stateDur >= STUCK_LOW_WARN_MS) {
      stuckLowReported = true;
      Serial.printf("[DIAG] PIR continuously LOW for %lus (either room is still or verify 5V VCC / jumper / sensitivity pot)\n",
                    stateDur / 1000UL);
    }
  }

  // 6. Flicker-free OLED update
  renderOled(warmupRemSec, countdownRemSec);

  // 7. Periodic 1-second Serial Monitor telemetry
  if (lastSerialMs == 0 || (now - lastSerialMs >= SERIAL_LOG_MS)) {
    lastSerialMs = now;
    if (dhtValid) {
      Serial.printf("[TELEMETRY] Temp=%.2fC | Hum=%.2f%% | GPIO27=%d | Motion=%s | LED=%s | Countdown=%lds | Warmup=%s(%lds)\n",
                    tempC,
                    humPct,
                    pirRaw,
                    !pirReady ? "IGNORED_WARMUP" : (pirRaw == HIGH ? "DETECTED" : "NONE"),
                    ledOn ? "ON" : "OFF",
                    countdownRemSec,
                    pirReady ? "READY" : "WARMING",
                    warmupRemSec);
    } else {
      Serial.printf("[TELEMETRY] Temp=NaN | Hum=NaN | GPIO27=%d | Motion=%s | LED=%s | Countdown=%lds | Warmup=%s(%lds)\n",
                    pirRaw,
                    !pirReady ? "IGNORED_WARMUP" : (pirRaw == HIGH ? "DETECTED" : "NONE"),
                    ledOn ? "ON" : "OFF",
                    countdownRemSec,
                    pirReady ? "READY" : "WARMING",
                    warmupRemSec);
    }
  }
}
