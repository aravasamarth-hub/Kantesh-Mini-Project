/*
 * NOVA AI — SmartRoom AI
 * Phase 8 Integrated ESP32 Serial Bridge Sketch: 13_nova_esp32_serial_bridge.ino
 *
 * Verified Hardware Configuration (COM4 CP210x):
 *   - DHT22: DATA -> GPIO4
 *   - HC-SR501 PIR: OUT -> GPIO27 (INPUT_PULLDOWN, 60s stabilization)
 *   - External LED: GPIO23 + 220 ohm resistor (Active HIGH, init OFF)
 *   - OLED SSD1306 128x64 (0x3C): SDA -> GPIO21, SCL -> GPIO22 (100 kHz)
 *   - MQ-135 Analog: GPIO32 via 10k/10k voltage divider (12-bit, ADC_11db, no pinMode)
 *   - Buzzer (HYDZ 5V two-pin, reserved): GPIO25 (default OFF; BUZZER_GPIO_VERIFIED=false until electrical check)
 *
 * Phase 13 Features:
 *   - Emits @NOVA_JSON:{...} telemetry over 115200 baud every 2.0s (+ on changes)
 *   - Accepts serial commands: LIGHT_ON | LIGHT_OFF | LIGHT_AUTO | STATUS
 *     plus buzzer commands: BUZZER_ON | BUZZER_OFF | BUZZER_SILENCE | BUZZER_BEEP3 | BUZZER_TEST
 *   - Non-blocking millis() 3-beep pattern & 15s automatic buzzer timeout (prevents continuous buzzing)
 *   - Preserves 60s PIR stabilization, 30s auto-off countdown, 3s boot animation,
 *     and 3 alternating non-flickering OLED pages.
 *   - Never fabricates sensor data; keeps MQ-135 marked uncalibrated.
 *   - Does NOT physically energize GPIO25 while BUZZER_GPIO_VERIFIED=false.
 */

#include <Arduino.h>
#include <Wire.h>
#include <DHT.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <ArduinoJson.h>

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
#define BUZZER_PIN        25
#define BUZZER_D5_PIN     5
#define D5_BEEP_ON_MS     120UL
#define D5_BEEP_OFF_MS    180UL

// SAFETY GATE: Set true ONLY after confirming 5V buzzer current/transistor driver compatibility on GPIO25.
#define BUZZER_GPIO_VERIFIED  false

#define DHT_INTERVAL_MS       2500UL
#define MQ_SAMPLE_MS          250UL
#define MQ_TREND_PUSH_MS      2500UL
#define JSON_EMIT_MS          2000UL
#define PAGE_SWITCH_MS        5000UL
#define PIR_WARMUP_MS         60000UL
#define MQ_WARMUP_MS          60000UL
#define LIGHT_AUTO_OFF_MS     30000UL
#define BUZZER_MAX_ON_MS      15000UL
#define BUZZER_BEEP_ON_MS     150UL
#define BUZZER_BEEP_OFF_MS    150UL
#define MQ_REL_DELTA_HIGH     450.0f
#define MQ_REL_DELTA_LOW      250.0f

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

// PIR + Lighting State
int pirRaw = LOW;
int prevPirRaw = -1;
bool pirReady = false;
bool ledOn = false;
bool lightAutoMode = true;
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
bool mqBaselineSet = false;
float mqBaselineAdc = 0.0f;
int mqConsecZero = 0;
int mqConsecSat = 0;
bool mqPersistentZero = false;
bool mqSaturated = false;
bool mqWarmupDone = false;

int mqTrend[MQ_TREND_POINTS];
int mqTrendCount = 0;
bool mqRelAlertActive = false;

// Buzzer State (Non-blocking millis() controller on GPIO25)
enum BuzzerMode : uint8_t {
  BUZZER_MODE_OFF = 0,
  BUZZER_MODE_ON = 1,
  BUZZER_MODE_BEEP3 = 2
};
BuzzerMode buzzerMode = BUZZER_MODE_OFF;
bool buzzerPinOn = false;
bool buzzerSilenced = false;
unsigned long buzzerStartMs = 0;
unsigned long buzzerStepMs = 0;
uint8_t buzzerBeepStep = 0; // 0..5 across 3 ON/OFF pairs

// Timing & UI
uint8_t currentPage = 0;
unsigned long lastPageSwitchMs = 0;
unsigned long lastDhtMs = 0;
unsigned long lastMqSampleMs = 0;
unsigned long lastMqTrendMs = 0;
unsigned long lastJsonMs = 0;
unsigned long oledLastSignature = 0;
bool oledNeedsRedraw = true;
String rxBuffer = "";

void applyBuzzerOutput(bool logicalOn) {
  buzzerPinOn = logicalOn;
  // Mandatory electrical safety gate: NEVER energize GPIO25 unless BUZZER_GPIO_VERIFIED is true
  if (BUZZER_GPIO_VERIFIED) {
    digitalWrite(BUZZER_PIN, logicalOn ? HIGH : LOW);
  } else {
    digitalWrite(BUZZER_PIN, LOW);
  }
}

void buzzerTurnOff(bool markSilenced) {
  buzzerMode = BUZZER_MODE_OFF;
  buzzerBeepStep = 0;
  if (markSilenced) buzzerSilenced = true;
  applyBuzzerOutput(false);
  oledNeedsRedraw = true;
}

void buzzerTurnOn(unsigned long now) {
  buzzerSilenced = false;
  buzzerMode = BUZZER_MODE_ON;
  buzzerStartMs = now;
  applyBuzzerOutput(true);
  oledNeedsRedraw = true;
}

void buzzerStartBeep3(unsigned long now) {
  buzzerSilenced = false;
  buzzerMode = BUZZER_MODE_BEEP3;
  buzzerStartMs = now;
  buzzerStepMs = now;
  buzzerBeepStep = 0;
  applyBuzzerOutput(true);
  oledNeedsRedraw = true;
}

void updateBuzzerNonBlocking(unsigned long now) {
  if (buzzerMode == BUZZER_MODE_OFF) {
    if (buzzerPinOn) applyBuzzerOutput(false);
    return;
  }
  // Safety automatic timeout prevents continuous unintended buzzing
  if (now - buzzerStartMs >= BUZZER_MAX_ON_MS) {
    buzzerTurnOff(false);
    return;
  }
  if (buzzerMode == BUZZER_MODE_BEEP3) {
    unsigned long phaseDur = (buzzerBeepStep % 2 == 0) ? BUZZER_BEEP_ON_MS : BUZZER_BEEP_OFF_MS;
    if (now - buzzerStepMs >= phaseDur) {
      buzzerStepMs = now;
      buzzerBeepStep++;
      if (buzzerBeepStep >= 6) {
        buzzerTurnOff(false);
      } else {
        applyBuzzerOutput((buzzerBeepStep % 2) == 0);
      }
    }
  }
}

const char* getBuzzerCommandLabel() {
  if (buzzerMode == BUZZER_MODE_ON) return "ON";
  if (buzzerMode == BUZZER_MODE_BEEP3) return "BEEP3";
  return buzzerSilenced ? "SILENCED" : "OFF";
}

const char* getBuzzerModeLabel() {
  if (!BUZZER_GPIO_VERIFIED) return "LOCKED_OFF";
  return getBuzzerCommandLabel();
}

long getBuzzerTimeoutRemSec(unsigned long now) {
  if (buzzerMode == BUZZER_MODE_OFF) return 0;
  unsigned long maxMs = (buzzerMode == BUZZER_MODE_BEEP3) ? (BUZZER_BEEP_ON_MS * 3UL + BUZZER_BEEP_OFF_MS * 3UL) : BUZZER_MAX_ON_MS;
  if (now - buzzerStartMs >= maxMs) return 0;
  return (long)((maxMs - (now - buzzerStartMs) + 999UL) / 1000UL);
}

void emitBuzzerAck(const char* rawCmd, unsigned long now) {
  JsonDocument ack;
  ack["cmd"] = rawCmd;
  ack["buzzer_cmd"] = getBuzzerCommandLabel();
  ack["buzzer_mode"] = getBuzzerModeLabel();
  ack["gpio_energized"] = BUZZER_GPIO_VERIFIED ? buzzerPinOn : false;
  ack["gpio_verified"] = BUZZER_GPIO_VERIFIED;
  ack["silenced"] = buzzerSilenced;
  ack["timeout_rem_s"] = getBuzzerTimeoutRemSec(now);
  Serial.print("@BUZZER_ACK:");
  serializeJson(ack, Serial);
  Serial.println();
}

// Verified D5 (GPIO5) non-blocking 3-short-beep state machine (always returns LOW after 3 beeps)
bool d5BeepActive = false;
uint8_t d5BeepStep = 0;
unsigned long d5BeepStepMs = 0;

void startD5Beep3(unsigned long now) {
  d5BeepActive = true;
  d5BeepStep = 0;
  d5BeepStepMs = now;
  digitalWrite(BUZZER_D5_PIN, HIGH);
}

void updateD5Beep3NonBlocking(unsigned long now) {
  if (!d5BeepActive) return;
  unsigned long phaseDur = (d5BeepStep % 2 == 0) ? D5_BEEP_ON_MS : D5_BEEP_OFF_MS;
  if (now - d5BeepStepMs >= phaseDur) {
    d5BeepStepMs = now;
    d5BeepStep++;
    if (d5BeepStep >= 6) {
      d5BeepActive = false;
      d5BeepStep = 0;
      digitalWrite(BUZZER_D5_PIN, LOW);
      Serial.println("[DONE] D5_BEEP3 complete; GPIO5 LOW.");
    } else {
      digitalWrite(BUZZER_D5_PIN, (d5BeepStep % 2 == 0) ? HIGH : LOW);
    }
  }
}

void setLed(bool on) {
  ledOn = on;
  digitalWrite(LED_PIN, on ? HIGH : LOW);
}

void playStartupAnimation() {
  if (!oledOk) return;
  const int steps = 30;
  for (int i = 0; i <= steps; i++) {
    int pct = (i * 100) / steps;
    display.clearDisplay();
    display.drawRoundRect(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, 6, SSD1306_WHITE);

    int radius = 5 + (i % 4);
    display.drawCircle(20, 21, radius, SSD1306_WHITE);
    display.fillCircle(20, 21, 3, SSD1306_WHITE);

    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(2);
    display.setCursor(22, 13);
    display.print("JARVIS");

    display.setTextSize(1);
    display.setCursor(16, 33);
    display.print("SmartRoom AI");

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
  for (int i = 0; i < mqBufCount; i++) {
    sumAdc += mqRawBuf[i];
  }
  mqFilteredAdc = (float)sumAdc / (float)mqBufCount;

  if (!mqWarmupDone && (now - warmupStartMs >= MQ_WARMUP_MS)) {
    mqWarmupDone = true;
    if (!mqBaselineSet && !mqPersistentZero && !mqSaturated) {
      mqBaselineAdc = mqFilteredAdc;
      mqBaselineSet = true;
    }
  }
  if (!mqBaselineSet && mqBufCount >= 4 && !mqPersistentZero && !mqSaturated) {
    mqBaselineAdc = mqFilteredAdc;
    mqBaselineSet = true;
  }

  if (mqBaselineSet && mqWarmupDone && !mqPersistentZero && !mqSaturated) {
    float delta = mqFilteredAdc - mqBaselineAdc;
    if (!mqRelAlertActive && delta >= MQ_REL_DELTA_HIGH) {
      mqRelAlertActive = true;
      if (!buzzerSilenced && BUZZER_GPIO_VERIFIED && buzzerMode == BUZZER_MODE_OFF) {
        buzzerStartBeep3(now);
      }
    } else if (mqRelAlertActive && delta <= MQ_REL_DELTA_LOW) {
      mqRelAlertActive = false;
      buzzerSilenced = false;
    }
  } else {
    mqRelAlertActive = false;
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

void emitJsonTelemetry(unsigned long now, long warmupRemSec, long countdownRemSec) {
  JsonDocument doc;
  doc["board"] = "nova-esp32-phase8";
  if (dhtValid) {
    doc["temp_c"] = serialized(String(tempC, 2));
    doc["hum_pct"] = serialized(String(humPct, 2));
  } else {
    doc["temp_c"] = nullptr;
    doc["hum_pct"] = nullptr;
  }
  doc["dht_ok"] = dhtValid;
  doc["pir"] = (pirRaw == HIGH) ? 1 : 0;
  doc["pir_ready"] = pirReady;
  doc["warmup_rem_s"] = warmupRemSec;
  doc["led_on"] = ledOn;
  doc["light_auto"] = lightAutoMode;
  doc["auto_off_rem_s"] = countdownRemSec;
  doc["mq_raw"] = mqRawLatest;
  doc["mq_filt"] = serialized(String(mqFilteredAdc, 1));
  doc["mq_mv"] = mqMvLatest;
  doc["mq_delta"] = mqBaselineSet ? (int)roundf(mqFilteredAdc - mqBaselineAdc) : 0;
  doc["mq_diag"] = getMqDiagStatus();
  doc["mq_alert"] = mqRelAlertActive;
  doc["buzzer_on"] = BUZZER_GPIO_VERIFIED ? buzzerPinOn : false;
  doc["buzzer_cmd"] = getBuzzerCommandLabel();
  doc["buzzer_mode"] = getBuzzerModeLabel();
  doc["buzzer_silenced"] = buzzerSilenced;
  doc["buzzer_verified"] = BUZZER_GPIO_VERIFIED;
  doc["buzzer_timeout_rem_s"] = getBuzzerTimeoutRemSec(now);
  doc["uptime_ms"] = now;

  Serial.print("@NOVA_JSON:");
  serializeJson(doc, Serial);
  Serial.println();
}

void handleSerialCommand(String cmd, unsigned long now, long warmupRemSec, long countdownRemSec) {
  cmd.trim();
  cmd.toUpperCase();
  if (cmd.length() == 0) return;

  if (cmd == "LIGHT_ON") {
    lightAutoMode = false;
    offTimerActive = false;
    setLed(true);
    oledNeedsRedraw = true;
    emitJsonTelemetry(now, warmupRemSec, 0);
  } else if (cmd == "LIGHT_OFF") {
    lightAutoMode = false;
    offTimerActive = false;
    setLed(false);
    oledNeedsRedraw = true;
    emitJsonTelemetry(now, warmupRemSec, 0);
  } else if (cmd == "LIGHT_AUTO") {
    lightAutoMode = true;
    if (pirReady && pirRaw == HIGH) {
      setLed(true);
      offTimerActive = false;
    } else if (pirReady && ledOn) {
      offTimerActive = true;
      offTimerStartMs = now;
    } else if (!pirReady) {
      setLed(false);
      offTimerActive = false;
    }
    oledNeedsRedraw = true;
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
  } else if (cmd == "BUZZER_ON") {
    buzzerTurnOn(now);
    emitBuzzerAck("BUZZER_ON", now);
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
  } else if (cmd == "BUZZER_OFF") {
    buzzerTurnOff(false);
    emitBuzzerAck("BUZZER_OFF", now);
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
  } else if (cmd == "BUZZER_SILENCE") {
    buzzerTurnOff(true);
    emitBuzzerAck("BUZZER_SILENCE", now);
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
  } else if (cmd == "BUZZER_BEEP3" || cmd == "BUZZER_TEST") {
    buzzerStartBeep3(now);
    emitBuzzerAck("BUZZER_BEEP3", now);
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
  } else if (cmd == "D5_BEEP3") {
    startD5Beep3(now);
    Serial.println("[ACK] D5_BEEP3 started (3 short beeps on GPIO5).");
  } else if (cmd == "STATUS") {
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
  }
}

void drawHeader(const char* rightTag) {
  display.fillRoundRect(0, 0, SCREEN_WIDTH, 13, 3, SSD1306_WHITE);
  display.setTextColor(SSD1306_BLACK);
  display.setTextSize(1);
  display.setCursor(5, 3);
  display.print("JARVIS AI");
  display.setCursor(74, 3);
  display.print(rightTag);
  display.setTextColor(SSD1306_WHITE);
}

void renderOledIfChanged(long warmupRemSec, long countdownRemSec) {
  if (!oledOk) return;

  unsigned long sig = ((unsigned long)currentPage << 28) ^
                      ((unsigned long)(pirRaw ? 1 : 0) << 27) ^
                      ((unsigned long)(ledOn ? 1 : 0) << 26) ^
                      ((unsigned long)(lightAutoMode ? 1 : 0) << 25) ^
                      ((unsigned long)(pirReady ? 1 : 0) << 24) ^
                      ((unsigned long)(buzzerPinOn ? 1 : 0) << 23) ^
                      ((unsigned long)(buzzerSilenced ? 1 : 0) << 22) ^
                      ((unsigned long)warmupRemSec << 16) ^
                      ((unsigned long)countdownRemSec << 8) ^
                      ((unsigned long)((int)roundf(mqFilteredAdc) & 0xFF));

  if (!oledNeedsRedraw && sig == oledLastSignature) return;
  oledLastSignature = sig;
  oledNeedsRedraw = false;

  display.clearDisplay();

  if (currentPage == 0) {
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
    drawHeader(lightAutoMode ? "2/3 AUTO" : "2/3 MAN");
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
    if (buzzerPinOn && BUZZER_GPIO_VERIFIED) {
      display.print("BUZ:ACTIVE (15s MAX)");
    } else if (!lightAutoMode) {
      display.print("MODE: MANUAL OVERRIDE");
    } else if (!pirReady) {
      display.print("AUTO OFF: HOLD (WARM)");
    } else if (pirRaw == HIGH && ledOn) {
      display.print("AUTO OFF: ACTIVE");
    } else if (ledOn && offTimerActive) {
      display.printf("AUTO OFF IN: %2lds", countdownRemSec);
    } else {
      display.print("AUTO OFF: IDLE");
    }
  } else {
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

  // Safe buzzer startup: force LOW before OUTPUT and hold OFF
  digitalWrite(BUZZER_PIN, LOW);
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, LOW);
  buzzerTurnOff(false);

  // Verified D5 (GPIO5) buzzer pin initialized safely LOW until D5_BEEP3
  digitalWrite(BUZZER_D5_PIN, LOW);
  pinMode(BUZZER_D5_PIN, OUTPUT);
  digitalWrite(BUZZER_D5_PIN, LOW);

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
  Serial.println("NOVA AI — Phase 8 Integrated ESP32 Serial Bridge");
  Serial.println("======================================================================");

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
  lastJsonMs = 0;
}

void loop() {
  unsigned long now = millis();

  readDhtNonBlocking(now);
  sampleMq135NonBlocking(now);
  updateBuzzerNonBlocking(now);
  updateD5Beep3NonBlocking(now);

  pirRaw = digitalRead(PIR_PIN);
  long warmupRemSec = 0;
  if (!pirReady) {
    unsigned long elapsed = now - warmupStartMs;
    if (elapsed >= PIR_WARMUP_MS) {
      pirReady = true;
      prevPirRaw = pirRaw;
      oledNeedsRedraw = true;
    } else {
      warmupRemSec = (long)((PIR_WARMUP_MS - elapsed + 999UL) / 1000UL);
      if (lightAutoMode) {
        setLed(false);
        offTimerActive = false;
      }
    }
  }

  long countdownRemSec = 0;
  if (pirReady) {
    if (pirRaw != prevPirRaw) {
      prevPirRaw = pirRaw;
      oledNeedsRedraw = true;
    }
    if (lightAutoMode) {
      if (pirRaw == HIGH) {
        if (!ledOn) {
          setLed(true);
          oledNeedsRedraw = true;
        }
        if (offTimerActive) {
          offTimerActive = false;
          oledNeedsRedraw = true;
        }
      } else {
        if (ledOn && !offTimerActive) {
          offTimerActive = true;
          offTimerStartMs = now;
          oledNeedsRedraw = true;
        }
        if (ledOn && offTimerActive) {
          unsigned long lowElapsed = now - offTimerStartMs;
          if (lowElapsed >= LIGHT_AUTO_OFF_MS) {
            offTimerActive = false;
            setLed(false);
            oledNeedsRedraw = true;
          } else {
            countdownRemSec = (long)((LIGHT_AUTO_OFF_MS - lowElapsed + 999UL) / 1000UL);
          }
        }
      }
    }
  }

  while (Serial.available() > 0) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (rxBuffer.length() > 0) {
        handleSerialCommand(rxBuffer, now, warmupRemSec, countdownRemSec);
        rxBuffer = "";
      }
    } else if (rxBuffer.length() < 64) {
      rxBuffer += ch;
    }
  }

  if (now - lastPageSwitchMs >= PAGE_SWITCH_MS) {
    lastPageSwitchMs = now;
    currentPage = (currentPage + 1) % 3;
    oledNeedsRedraw = true;
  }
  renderOledIfChanged(warmupRemSec, countdownRemSec);

  if (lastJsonMs == 0 || (now - lastJsonMs >= JSON_EMIT_MS)) {
    lastJsonMs = now;
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
  }
}
