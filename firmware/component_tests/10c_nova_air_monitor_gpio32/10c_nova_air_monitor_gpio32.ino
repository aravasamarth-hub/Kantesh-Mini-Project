/*
 * NOVA AI â€” SmartRoom AI
 * Phase 5 Standalone Integration: 10c_nova_air_monitor_gpio32.ino
 *
 * Hardware Configuration (ESP32 DevKit V1 â€” CP210x COM4 ONLY):
 *   - DHT22: DATA -> GPIO4 (VCC -> 3V3, GND -> GND)
 *   - HC-SR501 PIR: OUT -> GPIO27 (INPUT_PULLDOWN)
 *   - External LED: GPIO23 + 220 ohm series resistor (Active HIGH, init OFF)
 *   - OLED SSD1306 128x64 (0x3C): SDA -> GPIO21, SCL -> GPIO22 (100 kHz)
 *   - MQ-135 Analog: AO -> 10k/10k voltage divider -> GPIO34 (ADC1, 12-bit, ADC_11db)
 *     (MQ-135 powered separately from USB Arduino UNO 5V with common GND)
 *
 * Scientific Integrity & Safety:
 *   - Reports raw ADC (0-4095), moving-average filtered ADC, GPIO32 millivolts,
 *     and relative baseline delta ONLY.
 *   - Does NOT fabricate AQI, CO2 ppm, gas concentrations, pollution percentages,
 *     or safety classifications.
 *   - Keep ACTUATORS_VERIFIED=false in main firmware; relay, fan, and buzzer remain OFF.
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
#define MQ135_PIN         32

#define DHT_INTERVAL_MS       2500UL
#define MQ_SAMPLE_MS          250UL
#define MQ_TREND_PUSH_MS      2500UL
#define SERIAL_PRINT_MS       2500UL
#define PAGE_SWITCH_MS        5000UL
#define PIR_WARMUP_MS         60000UL
#define MQ_WARMUP_MS          60000UL
#define LIGHT_AUTO_OFF_MS     30000UL

#define MQ_MA_WINDOW          16
#define MQ_TREND_POINTS       30
#define MQ_ZERO_THRESH        5
#define MQ_SAT_THRESH         4090
#define MQ_FAULT_CONSEC       10

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);
DHT dht(DHT_PIN, DHT_TYPE);

// 12x12 Monochrome Icons
static const unsigned char PROGMEM ICON_THERM_12x12[] = {
  0x0C, 0x00, 0x12, 0x00, 0x12, 0x00, 0x16, 0x00, 0x16, 0x00, 0x16, 0x00,
  0x29, 0x00, 0x4D, 0x80, 0x4D, 0x80, 0x40, 0x80, 0x3F, 0x00, 0x00, 0x00
};

static const unsigned char PROGMEM ICON_DROP_12x12[] = {
  0x04, 0x00, 0x0E, 0x00, 0x0E, 0x00, 0x1F, 0x00, 0x3F, 0x80, 0x3B, 0x80,
  0x73, 0xC0, 0x73, 0xC0, 0x7F, 0xC0, 0x3F, 0x80, 0x1F, 0x00, 0x00, 0x00
};

static const unsigned char PROGMEM ICON_MOTION_12x12[] = {
  0x0C, 0x00, 0x0C, 0x00, 0x00, 0x00, 0x3F, 0x00, 0x4C, 0x80, 0x0C, 0x00,
  0x1E, 0x00, 0x12, 0x00, 0x21, 0x00, 0x40, 0x80, 0x00, 0x00, 0x00, 0x00
};

static const unsigned char PROGMEM ICON_BULB_ON_12x12[] = {
  0x1E, 0x00, 0x3F, 0x00, 0x7F, 0x80, 0x7F, 0x80, 0x7F, 0x80, 0x3F, 0x00,
  0x1E, 0x00, 0x1E, 0x00, 0x0C, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00
};

static const unsigned char PROGMEM ICON_BULB_OFF_12x12[] = {
  0x1E, 0x00, 0x21, 0x00, 0x40, 0x80, 0x40, 0x80, 0x40, 0x80, 0x21, 0x00,
  0x1E, 0x00, 0x12, 0x00, 0x0C, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00
};

bool oledOk = false;

// DHT22 State
float tempC = NAN;
float humPct = NAN;
bool dhtValid = false;

// PIR + LED State
int pirRaw = LOW;
int prevPirRaw = -1;
bool pirReady = false;
bool ledOn = false;
bool offTimerActive = false;
unsigned long warmupStartMs = 0;
unsigned long offTimerStartMs = 0;

// MQ-135 State
int mqRawBuf[MQ_MA_WINDOW];
uint32_t mqMvBuf[MQ_MA_WINDOW];
int mqBufIdx = 0;
int mqBufCount = 0;
int mqRawLatest = 0;
uint32_t mqMvLatest = 0;
float mqFilteredAdc = 0.0f;
float mqFilteredMv = 0.0f;
bool mqBaselineSet = false;
float mqBaselineAdc = 0.0f;
int mqConsecZero = 0;
int mqConsecSat = 0;
bool mqPersistentZero = false;
bool mqSaturated = false;
bool mqWarmupDone = false;

int mqTrend[MQ_TREND_POINTS];
int mqTrendCount = 0;

// Scheduling & Page Rotation
uint8_t currentPage = 0; // 0, 1, 2
unsigned long lastPageSwitchMs = 0;
unsigned long lastDhtMs = 0;
unsigned long lastMqSampleMs = 0;
unsigned long lastMqTrendMs = 0;
unsigned long lastSerialMs = 0;
unsigned long oledLastSignature = 0;
bool oledNeedsRedraw = true;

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
    display.print("Air + Motion Boot");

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

const char* getMqDiagStatus() {
  if (mqPersistentZero) return "PERSISTENT_ZERO";
  if (mqSaturated) return "SATURATED";
  if (!mqWarmupDone) return "WARMING_UNCAL";
  return "OK_UNCALIBRATED";
}

void readDhtNonBlocking(unsigned long now) {
  if (lastDhtMs != 0 && (now - lastDhtMs < DHT_INTERVAL_MS)) return;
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
  if (currentPage == 0) oledNeedsRedraw = true;
}

void sampleMq135NonBlocking(unsigned long now) {
  if (lastMqSampleMs != 0 && (now - lastMqSampleMs < MQ_SAMPLE_MS)) return;
  lastMqSampleMs = now;

  mqRawLatest = analogRead(MQ135_PIN);
  mqMvLatest = analogReadMilliVolts(MQ135_PIN);

  if (mqRawLatest <= MQ_ZERO_THRESH) {
    mqConsecZero++;
    mqConsecSat = 0;
  } else if (mqRawLatest >= MQ_SAT_THRESH) {
    mqConsecSat++;
    mqConsecZero = 0;
  } else {
    mqConsecZero = 0;
    mqConsecSat = 0;
  }

  mqPersistentZero = (mqConsecZero >= MQ_FAULT_CONSEC);
  mqSaturated = (mqConsecSat >= MQ_FAULT_CONSEC);

  mqRawBuf[mqBufIdx] = mqRawLatest;
  mqMvBuf[mqBufIdx] = mqMvLatest;
  mqBufIdx = (mqBufIdx + 1) % MQ_MA_WINDOW;
  if (mqBufCount < MQ_MA_WINDOW) mqBufCount++;

  long sumAdc = 0;
  unsigned long sumMv = 0;
  for (int i = 0; i < mqBufCount; i++) {
    sumAdc += mqRawBuf[i];
    sumMv += mqMvBuf[i];
  }
  mqFilteredAdc = (float)sumAdc / (float)mqBufCount;
  mqFilteredMv = (float)sumMv / (float)mqBufCount;

  if (!mqWarmupDone && (now - warmupStartMs >= MQ_WARMUP_MS)) {
    mqWarmupDone = true;
    if (!mqBaselineSet && !mqPersistentZero && !mqSaturated) {
      mqBaselineAdc = mqFilteredAdc;
      mqBaselineSet = true;
    }
  }
  // Also seed initial baseline once window fills so relative change is visible early
  if (!mqBaselineSet && mqBufCount >= 4 && !mqPersistentZero && !mqSaturated) {
    mqBaselineAdc = mqFilteredAdc;
    mqBaselineSet = true;
  }

  if (lastMqTrendMs == 0 || (now - lastMqTrendMs >= MQ_TREND_PUSH_MS)) {
    lastMqTrendMs = now;
    int val = (int)roundf(mqFilteredAdc);
    if (mqTrendCount < MQ_TREND_POINTS) {
      mqTrend[mqTrendCount++] = val;
    } else {
      for (int i = 1; i < MQ_TREND_POINTS; i++) {
        mqTrend[i - 1] = mqTrend[i];
      }
      mqTrend[MQ_TREND_POINTS - 1] = val;
    }
    if (currentPage == 2) oledNeedsRedraw = true;
  }
}

void drawHeader(const char* rightTag) {
  display.fillRoundRect(0, 0, SCREEN_WIDTH, 13, 3, SSD1306_WHITE);
  display.setTextColor(SSD1306_BLACK);
  display.setTextSize(1);
  display.setCursor(5, 3);
  display.print("NOVA AI");
  display.setCursor(76, 3);
  display.print(rightTag);
  display.setTextColor(SSD1306_WHITE);
}

void renderOledIfChanged(long warmupRemSec, long countdownRemSec) {
  if (!oledOk) return;

  unsigned long sig = ((unsigned long)currentPage << 28) ^
                      ((unsigned long)(pirRaw ? 1 : 0) << 27) ^
                      ((unsigned long)(ledOn ? 1 : 0) << 26) ^
                      ((unsigned long)(pirReady ? 1 : 0) << 25) ^
                      ((unsigned long)warmupRemSec << 16) ^
                      ((unsigned long)countdownRemSec << 8) ^
                      ((unsigned long)((int)roundf(mqFilteredAdc) & 0xFF));

  if (!oledNeedsRedraw && sig == oledLastSignature) return;
  oledLastSignature = sig;
  oledNeedsRedraw = false;

  display.clearDisplay();

  if (currentPage == 0) {
    // PAGE 1: NOVA AI | Temperature | Humidity
    drawHeader("1/3 ENV");
    if (!dhtValid) {
      display.drawRoundRect(0, 17, SCREEN_WIDTH, 46, 4, SSD1306_WHITE);
      display.setTextSize(1);
      display.setCursor(12, 27);
      display.print("DHT22 SENSOR ERROR");
      display.setCursor(12, 41);
      display.print("Check GPIO4 wiring");
    } else {
      display.drawBitmap(4, 18, ICON_THERM_12x12, 12, 12, SSD1306_WHITE);
      display.setTextSize(1);
      display.setCursor(20, 21);
      display.print("TEMP");
      display.setTextSize(2);
      display.setCursor(52, 17);
      display.printf("%.1f", tempC);
      int degX = display.getCursorX() + 3;
      display.drawCircle(degX, 19, 2, SSD1306_WHITE);
      display.setCursor(degX + 5, 17);
      display.print("C");

      display.drawLine(4, 38, 123, 38, SSD1306_WHITE);

      display.drawBitmap(4, 43, ICON_DROP_12x12, 12, 12, SSD1306_WHITE);
      display.setTextSize(1);
      display.setCursor(20, 46);
      display.print("HUM");
      display.setTextSize(2);
      display.setCursor(52, 42);
      display.printf("%.1f%%", humPct);
    }
  } else if (currentPage == 1) {
    // PAGE 2: Motion status | Light status | Automatic OFF countdown
    drawHeader("2/3 PIR");
    display.drawBitmap(4, 17, ICON_MOTION_12x12, 12, 12, SSD1306_WHITE);
    display.setTextSize(1);
    display.setCursor(20, 19);
    if (!pirReady) {
      display.printf("PIR WARMUP: %lds", warmupRemSec);
    } else if (pirRaw == HIGH) {
      display.print("MOTION: DETECTED");
    } else {
      display.print("MOTION: CLEAR");
    }

    display.drawLine(4, 33, 123, 33, SSD1306_WHITE);

    display.drawBitmap(4, 37, ledOn ? ICON_BULB_ON_12x12 : ICON_BULB_OFF_12x12, 12, 12, SSD1306_WHITE);
    display.setCursor(20, 39);
    display.print(ledOn ? "LIGHT : ON" : "LIGHT : OFF");

    display.setCursor(20, 52);
    if (!pirReady) {
      display.print("AUTO OFF: HOLD (WARM)");
    } else if (pirRaw == HIGH && ledOn) {
      display.print("AUTO OFF: ACTIVE");
    } else if (ledOn && offTimerActive) {
      display.printf("AUTO OFF IN: %2lds", countdownRemSec);
    } else {
      display.print("AUTO OFF: IDLE");
    }
  } else {
    // PAGE 3: MQ-135 | Raw ADC | Millivolts | Trend Graph | Uncalibrated Status
    drawHeader("3/3 AIR");
    display.setTextSize(1);
    display.setCursor(2, 15);
    display.print("MQ135");
    display.setCursor(40, 15);
    display.printf("RAW:%4d", mqRawLatest);
    int delta = mqBaselineSet ? (int)roundf(mqFilteredAdc - mqBaselineAdc) : 0;
    display.setCursor(94, 15);
    display.printf("%+4d", delta);

    display.setCursor(2, 25);
    display.printf("%4lumV", (unsigned long)mqMvLatest);
    display.setCursor(52, 25);
    if (mqPersistentZero) {
      display.print("ZERO FAULT");
    } else if (mqSaturated) {
      display.print("SATURATED");
    } else if (!mqWarmupDone) {
      display.printf("WARM:%lds", warmupRemSec);
    } else {
      display.print("UNCALIBRATED");
    }

    // Trend Sparkline Box (x=2..125, y=35..62)
    display.drawRect(2, 35, 124, 28, SSD1306_WHITE);
    if (mqTrendCount >= 2) {
      int minV = mqTrend[0], maxV = mqTrend[0];
      for (int i = 1; i < mqTrendCount; i++) {
        if (mqTrend[i] < minV) minV = mqTrend[i];
        if (mqTrend[i] > maxV) maxV = mqTrend[i];
      }
      if ((maxV - minV) < 40) {
        int mid = (maxV + minV) / 2;
        minV = max(0, mid - 20);
        maxV = min(4095, mid + 20);
      }
      for (int i = 1; i < mqTrendCount; i++) {
        int x0 = 4 + ((i - 1) * 119) / (MQ_TREND_POINTS - 1);
        int x1 = 4 + (i * 119) / (MQ_TREND_POINTS - 1);
        int y0 = 60 - ((mqTrend[i - 1] - minV) * 23) / max(1, (maxV - minV));
        int y1 = 60 - ((mqTrend[i] - minV) * 23) / max(1, (maxV - minV));
        display.drawLine(x0, y0, x1, y1, SSD1306_WHITE);
      }
    }
  }

  display.display();
}

void setup() {
  digitalWrite(LED_PIN, LOW);
  pinMode(LED_PIN, OUTPUT);
  setLed(false);

  pinMode(PIR_PIN, INPUT_PULLDOWN);
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);
  (void)analogRead(MQ135_PIN);

  Serial.begin(115200);
  delay(400);

  Wire.begin(OLED_SDA, OLED_SCL);
  Wire.setClock(I2C_FREQ_HZ);

  Serial.println();
  Serial.println("======================================================================");
  Serial.println("NOVA AI â€” Phase 5: Air Quality (MQ-135) + Motion + Environment");
  Serial.println("======================================================================");
  Serial.println("Pins: DHT22=GPIO4 | PIR=GPIO27 | LED=GPIO23 | MQ135=GPIO32 (10k/10k)");
  Serial.println("NOTE: MQ-135 outputs uncalibrated relative ADC & mV only (no AQI/ppm).");
  Serial.println("----------------------------------------------------------------------");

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
  lastPageSwitchMs = now;
  lastDhtMs = 0;
  lastMqSampleMs = 0;
  lastMqTrendMs = 0;
  lastSerialMs = 0;
}

void loop() {
  unsigned long now = millis();

  // 1. Non-blocking DHT22 & MQ-135 sampling
  readDhtNonBlocking(now);
  sampleMq135NonBlocking(now);

  // 2. PIR 60-second warm-up & motion/30s auto-off logic
  pirRaw = digitalRead(PIR_PIN);
  long warmupRemSec = 0;
  if (!pirReady) {
    unsigned long elapsed = now - warmupStartMs;
    if (elapsed >= PIR_WARMUP_MS) {
      pirReady = true;
      prevPirRaw = pirRaw;
      oledNeedsRedraw = true;
      Serial.println("[PIR_READY] 60s stabilization complete. Motion detection ACTIVE.");
    } else {
      warmupRemSec = (long)((PIR_WARMUP_MS - elapsed + 999UL) / 1000UL);
      setLed(false);
      offTimerActive = false;
    }
  }

  long countdownRemSec = 0;
  if (pirReady) {
    if (pirRaw != prevPirRaw) {
      prevPirRaw = pirRaw;
      oledNeedsRedraw = true;
      Serial.printf("[PIR_EDGE] GPIO27 -> %s at %lums\n", pirRaw == HIGH ? "HIGH" : "LOW", now);
    }
    if (pirRaw == HIGH) {
      if (!ledOn) {
        setLed(true);
        oledNeedsRedraw = true;
        Serial.println("[LED_ACTION] Motion HIGH -> LED ON");
      }
      if (offTimerActive) {
        offTimerActive = false;
        oledNeedsRedraw = true;
        Serial.println("[TIMER_RESET] Motion returned -> 30s auto-off reset");
      }
    } else {
      if (ledOn && !offTimerActive) {
        offTimerActive = true;
        offTimerStartMs = now;
        oledNeedsRedraw = true;
        Serial.println("[TIMER_START] PIR LOW -> 30s auto-off started");
      }
      if (ledOn && offTimerActive) {
        unsigned long lowElapsed = now - offTimerStartMs;
        if (lowElapsed >= LIGHT_AUTO_OFF_MS) {
          offTimerActive = false;
          setLed(false);
          oledNeedsRedraw = true;
          Serial.println("[LED_ACTION] 30s continuous LOW -> LED OFF");
        } else {
          countdownRemSec = (long)((LIGHT_AUTO_OFF_MS - lowElapsed + 999UL) / 1000UL);
        }
      }
    }
  }

  // 3. Alternate 3 OLED pages every 5 seconds
  if (now - lastPageSwitchMs >= PAGE_SWITCH_MS) {
    lastPageSwitchMs = now;
    currentPage = (currentPage + 1) % 3;
    oledNeedsRedraw = true;
  }
  renderOledIfChanged(warmupRemSec, countdownRemSec);

  // 4. Print Serial Telemetry every 2.5 seconds
  if (lastSerialMs == 0 || (now - lastSerialMs >= SERIAL_PRINT_MS)) {
    lastSerialMs = now;
    int delta = mqBaselineSet ? (int)roundf(mqFilteredAdc - mqBaselineAdc) : 0;
    if (dhtValid) {
      Serial.printf("[ENV_AIR] Temp=%.2fC | Hum=%.2f%% | PIR=%d | LED=%s | MQ_Raw=%d | MQ_Filt=%.1f | GPIO32_mV=%lu | Delta=%+d | Diag=%s\n",
                    tempC, humPct, pirRaw, ledOn ? "ON" : "OFF",
                    mqRawLatest, mqFilteredAdc, (unsigned long)mqMvLatest, delta, getMqDiagStatus());
    } else {
      Serial.printf("[ENV_AIR] Temp=NaN | Hum=NaN | PIR=%d | LED=%s | MQ_Raw=%d | MQ_Filt=%.1f | GPIO32_mV=%lu | Delta=%+d | Diag=DHT_ERR,%s\n",
                    pirRaw, ledOn ? "ON" : "OFF",
                    mqRawLatest, mqFilteredAdc, (unsigned long)mqMvLatest, delta, getMqDiagStatus());
    }
  }
}

