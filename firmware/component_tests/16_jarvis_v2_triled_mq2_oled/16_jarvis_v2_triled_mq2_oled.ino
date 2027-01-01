/*
 * JARVIS AI — SmartRoom AI
 * Phase 32 Code-Cleaned ESP32 Sketch: 16_jarvis_v2_triled_mq2_oled.ino
 * (Full 5-page OLED, Tri-LED GREEN/YELLOW/RED, MQ-135 + MQ-2 diagnostics,
 *  safe BUZZER_GPIO_VERIFIED=0 gate on GPIO25 & verified D5 buzzer on GPIO5)
 */

#include <Arduino.h>
#include <Wire.h>
#include <DHT.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <ArduinoJson.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>

// Conditional compilation gates
#define MQ2_ENABLED           1
#define BUZZER_GPIO_VERIFIED  0

namespace jarvis {

constexpr uint8_t DHT_SENSOR_TYPE = DHT22;
constexpr uint8_t SCREEN_WIDTH = 128;
constexpr uint8_t SCREEN_HEIGHT = 64;
constexpr int8_t OLED_RESET = -1;
constexpr uint8_t OLED_ADDR = 0x3C;
constexpr uint8_t OLED_SDA = 21;
constexpr uint8_t OLED_SCL = 22;
constexpr uint32_t I2C_FREQ_HZ = 100000UL;

constexpr uint8_t DHT_PIN = 4;
constexpr uint8_t PIR_PIN = 27;
constexpr uint8_t LED_PIN = 23;
constexpr uint8_t LED_GREEN_PIN = 18;
constexpr uint8_t LED_RED_PIN = 19;
constexpr uint8_t MQ135_PIN = 32;
constexpr uint8_t MQ2_PIN = 35;
constexpr uint8_t BUZZER_PIN = 25;
constexpr uint8_t BUZZER_D5_PIN = 5;

constexpr uint32_t D5_BEEP_ON_MS = 120UL;
constexpr uint32_t D5_BEEP_OFF_MS = 180UL;
constexpr uint8_t OLED_PAGE_COUNT = 5;

constexpr uint32_t DHT_INTERVAL_MS = 2500UL;
constexpr uint32_t MQ_SAMPLE_MS = 250UL;
constexpr uint32_t MQ_TREND_PUSH_MS = 2500UL;
constexpr uint32_t JSON_EMIT_MS = 2000UL;
constexpr uint32_t PAGE_SWITCH_MS = 5000UL;
constexpr uint32_t PIR_WARMUP_MS = 60000UL;
constexpr uint32_t MQ_WARMUP_MS = 60000UL;
constexpr uint32_t LIGHT_AUTO_OFF_MS = 30000UL;
constexpr uint32_t BUZZER_MAX_ON_MS = 15000UL;
constexpr uint32_t BUZZER_BEEP_ON_MS = 150UL;
constexpr uint32_t BUZZER_BEEP_OFF_MS = 150UL;
constexpr uint32_t RED_BLINK_MS = 350UL;
constexpr uint32_t LED_TEST_MS = 3000UL;
constexpr uint32_t LED_SEQ_STEP_MS = 650UL;

constexpr float MQ_REL_DELTA_HIGH = 50.0F;
constexpr float MQ_REL_DELTA_LOW = 25.0F;
constexpr float MQ_DRIFT_BAND = 30.0F;
constexpr float TEMP_CRIT_C = 38.0F;

constexpr uint8_t MQ_MA_WINDOW = 16;
constexpr uint8_t MQ_TREND_POINTS = 30;
constexpr int MQ_ZERO_THRESH = 5;
constexpr int MQ_SAT_THRESH = 4090;
constexpr uint8_t MQ_FAULT_CONSEC = 10;

constexpr const char* MODE_AUTO = "AUTO";
constexpr const char* MODE_ON = "ON";
constexpr const char* MODE_OFF = "OFF";
constexpr const char* MODE_BLINK = "BLINK";
constexpr const char* MODE_TEST = "TEST";
constexpr const char* CMD_BUZZER_SILENCE = "BUZZER_SILENCE";
constexpr const char* LABEL_OFFLINE = "OFFLINE";
constexpr const char* LABEL_SILENCED = "SILENCED";
constexpr const char* LABEL_NOT_CONNECTED = "NOT_CONNECTED";

constexpr std::array<uint8_t, 24> ICON_THERM_12x12 PROGMEM = {
  0x0C, 0x00, 0x12, 0x00, 0x12, 0x00, 0x16, 0x00, 0x16, 0x00, 0x16, 0x00,
  0x29, 0x00, 0x4D, 0x80, 0x4D, 0x80, 0x40, 0x80, 0x3F, 0x00, 0x00, 0x00
};

constexpr std::array<uint8_t, 24> ICON_DROP_12x12 PROGMEM = {
  0x04, 0x00, 0x0E, 0x00, 0x0E, 0x00, 0x1F, 0x00, 0x3F, 0x80, 0x3B, 0x80,
  0x73, 0xC0, 0x73, 0xC0, 0x7F, 0xC0, 0x3F, 0x80, 0x1F, 0x00, 0x00, 0x00
};

constexpr std::array<uint8_t, 24> ICON_MOTION_12x12 PROGMEM = {
  0x0C, 0x00, 0x0C, 0x00, 0x00, 0x00, 0x3F, 0x00, 0x4C, 0x80, 0x0C, 0x00,
  0x1E, 0x00, 0x12, 0x00, 0x21, 0x00, 0x40, 0x80, 0x00, 0x00, 0x00, 0x00
};

constexpr std::array<uint8_t, 24> ICON_BULB_ON_12x12 PROGMEM = {
  0x1E, 0x00, 0x3F, 0x00, 0x7F, 0x80, 0x7F, 0x80, 0x7F, 0x80, 0x3F, 0x00,
  0x1E, 0x00, 0x1E, 0x00, 0x0C, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00
};

constexpr std::array<uint8_t, 24> ICON_BULB_OFF_12x12 PROGMEM = {
  0x1E, 0x00, 0x21, 0x00, 0x40, 0x80, 0x40, 0x80, 0x40, 0x80, 0x21, 0x00,
  0x1E, 0x00, 0x12, 0x00, 0x0C, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00
};

enum class BuzzerMode : uint8_t {
  Off = 0,
  On = 1,
  Beep3 = 2
};

struct MqChannelState {
  std::array<int, MQ_MA_WINDOW> rawBuf{};
  uint8_t bufIdx = 0;
  uint8_t bufCount = 0;
  int rawLatest = 0;
  uint32_t mvLatest = 0;
  float filteredAdc = 0.0F;
  bool baselineSet = false;
  float baselineAdc = 0.0F;
  uint8_t consecZero = 0;
  uint8_t consecSat = 0;
  bool persistentZero = false;
  bool saturated = false;
  bool relAlertActive = false;
};

struct LedChannelState {
  String mode = MODE_AUTO;
  String prevMode = MODE_AUTO;
  bool manualOn = false;
  bool blinkState = false;
  uint32_t testUntilMs = 0;
};

struct TriLedCmdSpec {
  const char* ackPrefix;
  const char* onCmd;
  const char* offCmd;
  const char* autoCmd;
  const char* blinkCmd;
  const char* testCmd;
  const char* altTestCmd;
};

inline constexpr TriLedCmdSpec GREEN_LED_CMD_SPEC = {
  "LED_GREEN", "LED_GREEN_ON", "LED_GREEN_OFF", "LED_GREEN_AUTO",
  "LED_GREEN_BLINK", "LED_GREEN_TEST", "LED_TEST_GREEN"
};

inline constexpr TriLedCmdSpec RED_LED_CMD_SPEC = {
  "LED_RED", "LED_RED_ON", "LED_RED_OFF", "LED_RED_AUTO",
  "LED_RED_BLINK", "LED_RED_TEST", "LED_TEST_RED"
};

struct FirmwareState {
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
  uint32_t warmupStartMs = 0;
  uint32_t offTimerStartMs = 0;

  // MQ-135 and MQ-2 State
  MqChannelState mq135State{};
  std::array<int, MQ_TREND_POINTS> mqTrend{};
  uint8_t mqTrendCount = 0;
  bool mqWarmupDone = false;
#if MQ2_ENABLED
  MqChannelState mq2State{};
#endif

  // Host synchronization state (from JARVIS backend for OLED pages 4 & 5 and RED alarm)
  bool hostFanCmdOn = false;
  bool hostFanLocked = true;
  bool hostUnoOnline = false;
  bool hostEmergency = false;
  String hostJarvisStatus = "STANDBY";

  // Buzzer State (Non-blocking millis() controller on GPIO25 + verified D5 on GPIO5)
  BuzzerMode buzzerMode = BuzzerMode::Off;
  bool buzzerPinOn = false;
  bool buzzerSilenced = false;
  uint32_t buzzerStartMs = 0;
  uint32_t buzzerStepMs = 0;
  uint8_t buzzerBeepStep = 0;

  bool d5BeepActive = false;
  bool d5Continuous = false;
  bool d5AutoAlarmActive = false;
  bool d5AutoToneHigh = false;
  uint8_t d5BeepStep = 0;
  uint8_t d5MaxSteps = 6;
  uint32_t d5BeepStartMs = 0;
  uint32_t d5BeepStepMs = 0;
  uint32_t d5AutoToggleMs = 0;
  bool buzzerD5AutoMode = true;
  bool prevRedAlertActive = false;

  // Tri-Color LED State
  LedChannelState greenLedState{};
  LedChannelState yellowLedState{};
  LedChannelState redLedState{};
  bool ledGreenOn = false;
  bool ledRedOn = false;
  bool redBlinkState = false;
  uint32_t lastRedBlinkMs = 0;
  uint32_t lastManualBlinkMs = 0;
  bool ledSeqActive = false;
  uint8_t ledSeqStep = 0;
  uint32_t ledSeqStepMs = 0;

  // Timing & UI
  uint8_t currentPage = 0;
  bool oledEnabled = true;
  bool oledAutoCycle = true;
  uint32_t lastPageSwitchMs = 0;
  uint32_t lastDhtMs = 0;
  uint32_t lastMqSampleMs = 0;
  uint32_t lastMqTrendMs = 0;
  uint32_t lastJsonMs = 0;
  uint32_t oledLastSignature = 0;
  bool oledNeedsRedraw = true;
  String rxBuffer = "";
};

static FirmwareState& fw() {
  static FirmwareState instance;
  return instance;
}

static Adafruit_SSD1306& oled() {
  static Adafruit_SSD1306 instance(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);
  return instance;
}

static DHT& dhtSensor() {
  static DHT instance(DHT_PIN, DHT_SENSOR_TYPE);
  return instance;
}

static bool isGpio25Verified() {
#if BUZZER_GPIO_VERIFIED
  return true;
#else
  return false;
#endif
}

static void applyBuzzerOutput(bool logicalOn) {
  fw().buzzerPinOn = logicalOn;
#if BUZZER_GPIO_VERIFIED
  digitalWrite(BUZZER_PIN, logicalOn ? HIGH : LOW);
#else
  digitalWrite(BUZZER_PIN, LOW);
#endif
}

static void buzzerTurnOff(bool markSilenced) {
  auto& s = fw();
  s.buzzerMode = BuzzerMode::Off;
  s.buzzerBeepStep = 0;
  if (markSilenced) {
    s.buzzerSilenced = true;
  }
  applyBuzzerOutput(false);
  s.oledNeedsRedraw = true;
}

static void buzzerTurnOn(uint32_t now) {
  auto& s = fw();
  s.buzzerSilenced = false;
  s.buzzerMode = BuzzerMode::On;
  s.buzzerStartMs = now;
  applyBuzzerOutput(true);
  s.oledNeedsRedraw = true;
}

static void buzzerStartBeep3(uint32_t now) {
  auto& s = fw();
  s.buzzerSilenced = false;
  s.buzzerMode = BuzzerMode::Beep3;
  s.buzzerStartMs = now;
  s.buzzerStepMs = now;
  s.buzzerBeepStep = 0;
  applyBuzzerOutput(true);
  s.oledNeedsRedraw = true;
}

static void updateBuzzerNonBlocking(uint32_t now) {
  auto& s = fw();
  if (s.buzzerMode == BuzzerMode::Off) {
    if (s.buzzerPinOn) {
      applyBuzzerOutput(false);
    }
    return;
  }
  if (now - s.buzzerStartMs >= BUZZER_MAX_ON_MS) {
    buzzerTurnOff(false);
    return;
  }
  if (s.buzzerMode != BuzzerMode::Beep3) {
    return;
  }
  const uint32_t phaseDur = ((s.buzzerBeepStep % 2) == 0) ? BUZZER_BEEP_ON_MS : BUZZER_BEEP_OFF_MS;
  if (now - s.buzzerStepMs < phaseDur) {
    return;
  }
  s.buzzerStepMs = now;
  s.buzzerBeepStep++;
  if (s.buzzerBeepStep >= 6) {
    buzzerTurnOff(false);
  } else {
    applyBuzzerOutput((s.buzzerBeepStep % 2) == 0);
  }
}

static const char* getBuzzerCommandLabel() {
  const auto& s = fw();
  if (s.buzzerMode == BuzzerMode::On) {
    return MODE_ON;
  }
  if (s.buzzerMode == BuzzerMode::Beep3) {
    return "BEEP3";
  }
  return s.buzzerSilenced ? LABEL_SILENCED : MODE_OFF;
}

static const char* getBuzzerModeLabel() {
  if (!isGpio25Verified()) {
    return "LOCKED_OFF";
  }
  return getBuzzerCommandLabel();
}

static long getBuzzerTimeoutRemSec(uint32_t now) {
  const auto& s = fw();
  if (s.buzzerMode == BuzzerMode::Off) {
    return 0;
  }
  const uint32_t maxMs = (s.buzzerMode == BuzzerMode::Beep3)
    ? (BUZZER_BEEP_ON_MS * 3UL + BUZZER_BEEP_OFF_MS * 3UL)
    : BUZZER_MAX_ON_MS;
  if (now - s.buzzerStartMs >= maxMs) {
    return 0;
  }
  return static_cast<long>((maxMs - (now - s.buzzerStartMs) + 999UL) / 1000UL);
}

static void emitBuzzerAck(const char* rawCmd, uint32_t now) {
  const auto& s = fw();
  JsonDocument ack;
  ack["cmd"] = rawCmd;
  ack["buzzer_cmd"] = getBuzzerCommandLabel();
  ack["buzzer_mode"] = getBuzzerModeLabel();
  ack["gpio_energized"] = isGpio25Verified() ? s.buzzerPinOn : false;
  ack["gpio_verified"] = isGpio25Verified();
  ack["silenced"] = s.buzzerSilenced;
  ack["timeout_rem_s"] = getBuzzerTimeoutRemSec(now);
  Serial.print("@BUZZER_ACK:");
  serializeJson(ack, Serial);
  Serial.println();
}

static void startD5BeepBurst(uint32_t now, uint8_t count) {
  auto& s = fw();
  s.d5Continuous = false;
  s.d5BeepActive = true;
  s.d5BeepStep = 0;
  s.d5MaxSteps = static_cast<uint8_t>(count * 2);
  s.d5BeepStartMs = now;
  s.d5BeepStepMs = now;
  digitalWrite(BUZZER_D5_PIN, HIGH);
}

static void startD5Continuous(uint32_t now) {
  auto& s = fw();
  s.d5BeepActive = true;
  s.d5Continuous = true;
  s.d5BeepStartMs = now;
  digitalWrite(BUZZER_D5_PIN, HIGH);
}

static void stopD5Buzzer() {
  auto& s = fw();
  s.d5BeepActive = false;
  s.d5Continuous = false;
  s.d5AutoAlarmActive = false;
  s.d5AutoToneHigh = false;
  s.d5BeepStep = 0;
  digitalWrite(BUZZER_D5_PIN, LOW);
}

static void updateD5AutoAlarm(uint32_t now, bool redAlertNow) {
  auto& s = fw();
  if (!redAlertNow && s.buzzerSilenced) {
    s.buzzerSilenced = false;
  }
  if (s.d5BeepActive) {
    s.d5AutoAlarmActive = false;
    return;
  }
  if (!s.buzzerD5AutoMode || s.buzzerSilenced || !redAlertNow) {
    if (s.d5AutoAlarmActive) {
      s.d5AutoAlarmActive = false;
      s.d5AutoToneHigh = false;
      digitalWrite(BUZZER_D5_PIN, LOW);
    }
    return;
  }
  if (!s.d5AutoAlarmActive) {
    s.d5AutoAlarmActive = true;
    s.d5AutoToneHigh = true;
    s.d5AutoToggleMs = now;
    digitalWrite(BUZZER_D5_PIN, HIGH);
    return;
  }
  const uint32_t phaseDur = s.d5AutoToneHigh ? D5_BEEP_ON_MS : D5_BEEP_OFF_MS;
  if (now - s.d5AutoToggleMs >= phaseDur) {
    s.d5AutoToggleMs = now;
    s.d5AutoToneHigh = !s.d5AutoToneHigh;
    digitalWrite(BUZZER_D5_PIN, s.d5AutoToneHigh ? HIGH : LOW);
  }
}

static void updateD5Beep3NonBlocking(uint32_t now) {
  auto& s = fw();
  if (!s.d5BeepActive) {
    return;
  }
  if (now - s.d5BeepStartMs >= BUZZER_MAX_ON_MS) {
    stopD5Buzzer();
    Serial.println("[DONE] D5 timeout (15s); GPIO5 LOW.");
    return;
  }
  if (s.d5Continuous) {
    return;
  }
  const uint32_t phaseDur = ((s.d5BeepStep % 2) == 0) ? D5_BEEP_ON_MS : D5_BEEP_OFF_MS;
  if (now - s.d5BeepStepMs < phaseDur) {
    return;
  }

  s.d5BeepStepMs = now;
  s.d5BeepStep++;
  if (s.d5BeepStep >= s.d5MaxSteps) {
    stopD5Buzzer();
    Serial.println("[DONE] D5 beep burst complete; GPIO5 LOW.");
  } else {
    digitalWrite(BUZZER_D5_PIN, ((s.d5BeepStep % 2) == 0) ? HIGH : LOW);
  }
}

static void setTriLed(bool g, bool y, bool r) {
  auto& s = fw();
  s.ledGreenOn = g;
  s.ledOn = y;
  s.ledRedOn = r;
  digitalWrite(LED_GREEN_PIN, g ? HIGH : LOW);
  digitalWrite(LED_PIN, y ? HIGH : LOW);
  digitalWrite(LED_RED_PIN, r ? HIGH : LOW);
}

static void setLed(bool on) {
  fw().ledOn = on;
  digitalWrite(LED_PIN, on ? HIGH : LOW);
}

static bool isRedAlertActive() {
  const auto& s = fw();
  const bool critTemp = s.dhtValid && (s.tempC >= TEMP_CRIT_C);
  const bool sensorWarn = (!s.dhtValid) || s.mq135State.persistentZero || s.mq135State.saturated;
#if MQ2_ENABLED
  const bool mqAlert = s.mq135State.relAlertActive || s.mq2State.relAlertActive;
#else
  const bool mqAlert = s.mq135State.relAlertActive;
#endif
  return s.hostEmergency || mqAlert || critTemp || sensorWarn;
}

static const char* getActiveLedLabel() {
  const auto& s = fw();
  if (isRedAlertActive() || s.ledRedOn) {
    return "RED";
  }
  if (s.ledOn) {
    return "YELLOW";
  }
  if (s.ledGreenOn) {
    return "GREEN";
  }
  return MODE_OFF;
}

static const char* computeOverallLedMode() {
  const auto& s = fw();
  const bool allAuto = (s.greenLedState.mode == MODE_AUTO)
    && (s.yellowLedState.mode == MODE_AUTO)
    && (s.redLedState.mode == MODE_AUTO);
  if (allAuto) {
    return MODE_AUTO;
  }

  const bool allManual = (s.greenLedState.mode != MODE_AUTO)
    && (s.yellowLedState.mode != MODE_AUTO)
    && (s.redLedState.mode != MODE_AUTO);
  if (allManual) {
    return "MANUAL";
  }
  return "MIXED";
}

static void expireChannelTestIfNeeded(LedChannelState& ch, uint32_t now, bool isYellow) {
  if (ch.mode != MODE_TEST) {
    return;
  }
  if (static_cast<int32_t>(now - ch.testUntilMs) < 0) {
    return;
  }

  auto& s = fw();
  ch.mode = ch.prevMode;
  ch.manualOn = (ch.prevMode == MODE_ON);
  if (isYellow) {
    s.lightAutoMode = (ch.prevMode == MODE_AUTO);
    if (!s.lightAutoMode) {
      setLed(ch.manualOn);
    }
  }
  s.oledNeedsRedraw = true;
}

static bool resolveChannelOutput(const LedChannelState& ch, bool autoValue) {
  if (ch.mode == MODE_AUTO) {
    return autoValue;
  }
  if (ch.mode == MODE_BLINK) {
    return ch.blinkState;
  }
  if (ch.mode == MODE_TEST) {
    return true;
  }
  return ch.manualOn;
}

static void tickManualLedBlinks(uint32_t now) {
  auto& s = fw();
  if (s.lastManualBlinkMs != 0 && (now - s.lastManualBlinkMs < RED_BLINK_MS)) {
    return;
  }
  s.lastManualBlinkMs = now;
  if (s.greenLedState.mode == MODE_BLINK) {
    s.greenLedState.blinkState = !s.greenLedState.blinkState;
  }
  if (s.yellowLedState.mode == MODE_BLINK) {
    s.yellowLedState.blinkState = !s.yellowLedState.blinkState;
  }
  if (s.redLedState.mode == MODE_BLINK) {
    s.redLedState.blinkState = !s.redLedState.blinkState;
  }
}

static bool stepLedTestSequence(uint32_t now) {
  auto& s = fw();
  if (!s.ledSeqActive) {
    return false;
  }
  if (now - s.ledSeqStepMs >= LED_SEQ_STEP_MS) {
    s.ledSeqStepMs = now;
    s.ledSeqStep++;
    if (s.ledSeqStep >= 3) {
      s.ledSeqActive = false;
      s.greenLedState.mode = s.greenLedState.prevMode;
      s.greenLedState.manualOn = (s.greenLedState.prevMode == MODE_ON);
      s.yellowLedState.mode = s.yellowLedState.prevMode;
      s.yellowLedState.manualOn = (s.yellowLedState.prevMode == MODE_ON);
      s.lightAutoMode = (s.yellowLedState.prevMode == MODE_AUTO);
      s.redLedState.mode = s.redLedState.prevMode;
      s.redLedState.manualOn = (s.redLedState.prevMode == MODE_ON);
      s.oledNeedsRedraw = true;
      return false;
    }
  }
  setTriLed(s.ledSeqStep == 0, s.ledSeqStep == 1, s.ledSeqStep == 2);
  return true;
}

static void updateTriLedAuto(uint32_t now) {
  auto& s = fw();
  expireChannelTestIfNeeded(s.greenLedState, now, false);
  expireChannelTestIfNeeded(s.yellowLedState, now, true);
  expireChannelTestIfNeeded(s.redLedState, now, false);
  tickManualLedBlinks(now);

  if (isRedAlertActive()) {
    s.ledSeqActive = false;
    if (s.lastRedBlinkMs == 0 || (now - s.lastRedBlinkMs >= RED_BLINK_MS)) {
      s.lastRedBlinkMs = now;
      s.redBlinkState = !s.redBlinkState;
      s.oledNeedsRedraw = true;
    }
    const bool autoYellow = (s.yellowLedState.mode == MODE_AUTO)
      ? (s.pirReady && (s.pirRaw == HIGH || s.offTimerActive))
      : s.yellowLedState.manualOn;
    setTriLed(false, autoYellow, s.redBlinkState);
    return;
  }

  if (stepLedTestSequence(now)) {
    return;
  }

  s.redBlinkState = false;
  const bool nextGreen = resolveChannelOutput(s.greenLedState, true);
  const bool nextYellow = resolveChannelOutput(s.yellowLedState, s.ledOn);
  const bool nextRed = resolveChannelOutput(s.redLedState, false);
  setTriLed(nextGreen, nextYellow, nextRed);
}

static void playStartupAnimation() {
  if (!fw().oledOk) {
    return;
  }
  auto& disp = oled();
  constexpr int steps = 30;
  for (int i = 0; i <= steps; i++) {
    const int pct = (i * 100) / steps;
    disp.clearDisplay();
    disp.drawRoundRect(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, 6, SSD1306_WHITE);

    const int radius = 5 + (i % 4);
    disp.drawCircle(20, 21, radius, SSD1306_WHITE);
    disp.fillCircle(20, 21, 3, SSD1306_WHITE);

    disp.setTextColor(SSD1306_WHITE);
    disp.setTextSize(2);
    disp.setCursor(22, 13);
    disp.print("JARVIS");
    disp.setTextSize(1);
    disp.setCursor(16, 33);
    disp.print("SmartRoom AI");

    constexpr int barX = 14;
    constexpr int barY = 47;
    constexpr int barW = 100;
    constexpr int barH = 10;
    disp.drawRoundRect(barX, barY, barW, barH, 3, SSD1306_WHITE);
    const int fillW = ((barW - 4) * pct) / 100;
    if (fillW > 0) {
      disp.fillRect(barX + 2, barY + 2, fillW, barH - 4, SSD1306_WHITE);
    }
    disp.display();
    delay(100);
  }
}

static const char* getMqChannelDiagStatus(const MqChannelState& ch, bool enabled) {
  if (!enabled) {
    return LABEL_NOT_CONNECTED;
  }
  if (ch.persistentZero) {
    return "PERSISTENT_ZERO";
  }
  if (ch.saturated) {
    return "SATURATED";
  }
  if (!fw().mqWarmupDone) {
    return "WARMING_UNCAL";
  }
  return "OK_UNCALIBRATED";
}

static void readDhtNonBlocking(uint32_t now) {
  auto& s = fw();
  if (s.lastDhtMs != 0 && (now - s.lastDhtMs < DHT_INTERVAL_MS)) {
    return;
  }
  s.lastDhtMs = now;

  const float t = dhtSensor().readTemperature();
  const float h = dhtSensor().readHumidity();
  if (std::isnan(t) || std::isnan(h) || t < -40.0F || t > 80.0F || h < 0.0F || h > 100.0F) {
    s.dhtValid = false;
    s.tempC = NAN;
    s.humPct = NAN;
  } else {
    s.dhtValid = true;
    s.tempC = t;
    s.humPct = h;
  }
  if (s.currentPage == 0) {
    s.oledNeedsRedraw = true;
  }
}

static void updateMqFaultCounters(MqChannelState& ch, int rawVal) {
  if (rawVal <= MQ_ZERO_THRESH) {
    ch.consecZero++;
    ch.consecSat = 0;
  } else if (rawVal >= MQ_SAT_THRESH) {
    ch.consecSat++;
    ch.consecZero = 0;
  } else {
    ch.consecZero = 0;
    ch.consecSat = 0;
  }
  ch.persistentZero = (ch.consecZero >= MQ_FAULT_CONSEC);
  ch.saturated = (ch.consecSat >= MQ_FAULT_CONSEC);
}

static void evaluateMqAlert(MqChannelState& ch, uint32_t now) {
  auto& s = fw();
  if (!ch.baselineSet || !s.mqWarmupDone || ch.persistentZero || ch.saturated) {
    ch.relAlertActive = false;
    return;
  }
  const float delta = ch.filteredAdc - ch.baselineAdc;
  if (!ch.relAlertActive && delta >= MQ_REL_DELTA_HIGH) {
    ch.relAlertActive = true;
    s.oledNeedsRedraw = true;
  } else if (ch.relAlertActive && delta <= MQ_REL_DELTA_LOW) {
    ch.relAlertActive = false;
    s.buzzerSilenced = false;
    s.oledNeedsRedraw = true;
  } else if (!ch.relAlertActive && delta > -MQ_DRIFT_BAND && delta < MQ_DRIFT_BAND) {
    ch.baselineAdc = (ch.baselineAdc * 0.995F) + (ch.filteredAdc * 0.005F);
  }
}

static void sampleMqChannel(
  MqChannelState& ch,
  uint8_t pin,
  uint32_t now,
  bool allowBaselineBeforeWarmup
) {
  ch.rawLatest = analogRead(pin);
  ch.mvLatest = analogReadMilliVolts(pin);
  updateMqFaultCounters(ch, ch.rawLatest);

  ch.rawBuf[ch.bufIdx] = ch.rawLatest;
  ch.bufIdx = static_cast<uint8_t>((ch.bufIdx + 1) % MQ_MA_WINDOW);
  if (ch.bufCount < MQ_MA_WINDOW) {
    ch.bufCount++;
  }

  long sumAdc = 0;
  for (uint8_t i = 0; i < ch.bufCount; i++) {
    sumAdc += ch.rawBuf[i];
  }
  ch.filteredAdc = static_cast<float>(sumAdc) / static_cast<float>(ch.bufCount);

  if ((allowBaselineBeforeWarmup || fw().mqWarmupDone) && !ch.baselineSet && ch.bufCount >= 4 && !ch.persistentZero && !ch.saturated) {
    ch.baselineAdc = ch.filteredAdc;
    ch.baselineSet = true;
  }
  evaluateMqAlert(ch, now);
}

static void pushMqTrendIfDue(uint32_t now) {
  auto& s = fw();
  if (s.lastMqTrendMs != 0 && (now - s.lastMqTrendMs < MQ_TREND_PUSH_MS)) {
    return;
  }
  s.lastMqTrendMs = now;

  const int val = static_cast<int>(std::lround(s.mq135State.filteredAdc));
  if (s.mqTrendCount < MQ_TREND_POINTS) {
    s.mqTrend[s.mqTrendCount++] = val;
  } else {
    std::copy(s.mqTrend.begin() + 1, s.mqTrend.end(), s.mqTrend.begin());
    s.mqTrend[MQ_TREND_POINTS - 1] = val;
  }
  if (s.currentPage == 1) {
    s.oledNeedsRedraw = true;
  }
}

static void sampleMqSensorsNonBlocking(uint32_t now) {
  auto& s = fw();
  if (s.lastMqSampleMs != 0 && (now - s.lastMqSampleMs < MQ_SAMPLE_MS)) {
    return;
  }
  s.lastMqSampleMs = now;

  if (!s.mqWarmupDone && (now - s.warmupStartMs >= MQ_WARMUP_MS)) {
    s.mqWarmupDone = true;
  }

  sampleMqChannel(s.mq135State, MQ135_PIN, now, true);
#if MQ2_ENABLED
  sampleMqChannel(s.mq2State, MQ2_PIN, now, false);
#endif
  pushMqTrendIfDue(now);
}

static void emitJsonTelemetry(uint32_t now, long warmupRemSec, long countdownRemSec) {
  const auto& s = fw();
  JsonDocument doc;
  doc["board"] = "jarvis-esp32-v3-phase30";
  if (s.dhtValid) {
    doc["temp_c"] = serialized(String(s.tempC, 2));
    doc["hum_pct"] = serialized(String(s.humPct, 2));
  } else {
    doc["temp_c"] = nullptr;
    doc["hum_pct"] = nullptr;
  }
  doc["dht_ok"] = s.dhtValid;
  doc["pir"] = (s.pirRaw == HIGH) ? 1 : 0;
  doc["pir_ready"] = s.pirReady;
  doc["warmup_rem_s"] = warmupRemSec;
  doc["led_on"] = s.ledOn;
  doc["light_auto"] = s.lightAutoMode;
  doc["auto_off_rem_s"] = countdownRemSec;

  doc["mq_raw"] = s.mq135State.rawLatest;
  doc["mq_filt"] = serialized(String(s.mq135State.filteredAdc, 1));
  doc["mq_mv"] = s.mq135State.mvLatest;
  doc["mq_delta"] = s.mq135State.baselineSet
    ? static_cast<int>(std::lround(s.mq135State.filteredAdc - s.mq135State.baselineAdc))
    : 0;
  doc["mq_diag"] = getMqChannelDiagStatus(s.mq135State, true);
  doc["mq_alert"] = s.mq135State.relAlertActive;

  doc["buzzer_on"] = isGpio25Verified() ? s.buzzerPinOn : false;
  doc["buzzer_cmd"] = getBuzzerCommandLabel();
  doc["buzzer_mode"] = getBuzzerModeLabel();
  doc["buzzer_silenced"] = s.buzzerSilenced;
  doc["buzzer_verified"] = isGpio25Verified();
  doc["buzzer_timeout_rem_s"] = getBuzzerTimeoutRemSec(now);

  doc["d5_on"] = (s.d5BeepActive || s.d5Continuous || s.d5AutoAlarmActive);
  doc["d5_mode"] = s.d5Continuous
    ? MODE_ON
    : (s.d5AutoAlarmActive ? "ALARM" : (s.d5BeepActive ? "BEEP" : (s.buzzerSilenced ? LABEL_SILENCED : MODE_OFF)));
  doc["d5_auto"] = s.buzzerD5AutoMode;
  doc["d5_silenced"] = s.buzzerSilenced;
  doc["d5_timeout_rem_s"] = (s.d5BeepActive || s.d5Continuous)
    ? static_cast<long>((BUZZER_MAX_ON_MS - std::min(BUZZER_MAX_ON_MS, now - s.d5BeepStartMs) + 999UL) / 1000UL)
    : 0;

  doc["oled_on"] = s.oledEnabled;
  doc["oled_auto"] = s.oledAutoCycle;
  doc["oled_page"] = s.currentPage;
  doc["oled_pages"] = OLED_PAGE_COUNT;

  doc["led_color"] = getActiveLedLabel();
  doc["led_mode"] = computeOverallLedMode();
  doc["green_led_on"] = s.ledGreenOn;
  doc["yellow_led_on"] = s.ledOn;
  doc["red_led_on"] = s.ledRedOn;
  doc["green_led_mode"] = s.greenLedState.mode;
  doc["yellow_led_mode"] = s.yellowLedState.mode;
  doc["red_led_mode"] = s.redLedState.mode;

#if MQ2_ENABLED
  doc["mq2_raw"] = s.mq2State.rawLatest;
  doc["mq2_mv"] = s.mq2State.mvLatest;
  doc["mq2_diag"] = getMqChannelDiagStatus(s.mq2State, true);
  doc["mq2_alert"] = s.mq2State.relAlertActive;
#else
  doc["mq2_raw"] = nullptr;
  doc["mq2_mv"] = nullptr;
  doc["mq2_diag"] = LABEL_NOT_CONNECTED;
  doc["mq2_alert"] = false;
#endif
  doc["uptime_ms"] = now;

  Serial.print("@NOVA_JSON:");
  serializeJson(doc, Serial);
  Serial.println();
}

static void syncYellowAutoHardware(uint32_t now) {
  auto& s = fw();
  if (s.pirReady && s.pirRaw == HIGH) {
    setLed(true);
    s.offTimerActive = false;
  } else if (s.pirReady && s.ledOn) {
    s.offTimerActive = true;
    s.offTimerStartMs = now;
  } else if (!s.pirReady) {
    setLed(false);
    s.offTimerActive = false;
  }
}

static void applyYellowLightState(bool on, uint32_t now) {
  auto& s = fw();
  s.ledSeqActive = false;
  s.lightAutoMode = false;
  s.yellowLedState.mode = on ? MODE_ON : MODE_OFF;
  s.yellowLedState.manualOn = on;
  s.offTimerActive = false;
  setLed(on);
  updateTriLedAuto(now);
  s.oledNeedsRedraw = true;
}

static bool handleLightAndYellowCommand(const String& cmd, uint32_t now, long warmupRemSec, long countdownRemSec) {
  auto& s = fw();
  if (cmd == "LIGHT_ON" || cmd == "LED_YELLOW_ON" || cmd == "LED_YELLOW") {
    applyYellowLightState(true, now);
    if (cmd == "LED_YELLOW") {
      Serial.println("[ACK] LED_YELLOW_ON");
    }
    emitJsonTelemetry(now, warmupRemSec, 0);
    return true;
  }
  if (cmd == "LIGHT_OFF" || cmd == "LED_YELLOW_OFF") {
    applyYellowLightState(false, now);
    emitJsonTelemetry(now, warmupRemSec, 0);
    return true;
  }
  if (cmd == "LIGHT_AUTO" || cmd == "LED_YELLOW_AUTO") {
    s.ledSeqActive = false;
    s.lightAutoMode = true;
    s.yellowLedState.mode = MODE_AUTO;
    syncYellowAutoHardware(now);
    updateTriLedAuto(now);
    s.oledNeedsRedraw = true;
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
    return true;
  }
  if (cmd == "LED_YELLOW_BLINK") {
    s.ledSeqActive = false;
    s.lightAutoMode = false;
    s.yellowLedState.mode = MODE_BLINK;
    s.yellowLedState.blinkState = true;
    s.offTimerActive = false;
    updateTriLedAuto(now);
    s.oledNeedsRedraw = true;
    emitJsonTelemetry(now, warmupRemSec, 0);
    return true;
  }
  if (cmd == "LED_YELLOW_TEST" || cmd == "LED_TEST_YELLOW") {
    s.ledSeqActive = false;
    if (s.yellowLedState.mode != MODE_TEST) {
      s.yellowLedState.prevMode = s.yellowLedState.mode;
    }
    s.yellowLedState.mode = MODE_TEST;
    s.yellowLedState.testUntilMs = now + LED_TEST_MS;
    updateTriLedAuto(now);
    s.oledNeedsRedraw = true;
    emitJsonTelemetry(now, warmupRemSec, 0);
    return true;
  }
  return false;
}

static bool handleBuzzerCommand(const String& cmd, uint32_t now, long warmupRemSec, long countdownRemSec) {
  auto& s = fw();
  if (cmd == "BUZZER_ON") {
    buzzerTurnOn(now);
    emitBuzzerAck("BUZZER_ON", now);
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
    return true;
  }
  if (cmd == "BUZZER_OFF" || cmd == CMD_BUZZER_SILENCE) {
    const bool silenced = (cmd == CMD_BUZZER_SILENCE);
    buzzerTurnOff(silenced);
    emitBuzzerAck(silenced ? CMD_BUZZER_SILENCE : "BUZZER_OFF", now);
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
    return true;
  }
  if (cmd == "BUZZER_BEEP3" || cmd == "BUZZER_TEST") {
    buzzerStartBeep3(now);
    emitBuzzerAck("BUZZER_BEEP3", now);
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
    return true;
  }
  if (cmd == "D5_BEEP1" || cmd == "D5_BEEP3" || cmd == "D5_BEEP4") {
    const uint8_t beeps = (cmd == "D5_BEEP1") ? 1 : ((cmd == "D5_BEEP4") ? 4 : 3);
    s.buzzerSilenced = false;
    s.buzzerD5AutoMode = false;
    startD5BeepBurst(now, beeps);
    Serial.printf("[ACK] %s started (%u short beeps on GPIO5).\n", cmd.c_str(), beeps);
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
    return true;
  }
  if (cmd == "D5_ON") {
    s.buzzerSilenced = false;
    s.buzzerD5AutoMode = false;
    startD5Continuous(now);
    Serial.println("[ACK] D5_ON active (GPIO5 HIGH, 15s max).");
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
    return true;
  }
  if (cmd == "D5_OFF" || cmd == "D5_SILENCE") {
    s.buzzerSilenced = (cmd == "D5_SILENCE");
    if (cmd == "D5_OFF") {
      s.buzzerD5AutoMode = false;
    }
    stopD5Buzzer();
    Serial.println("[ACK] D5_OFF (GPIO5 LOW).");
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
    return true;
  }
  if (cmd == "D5_AUTO") {
    s.buzzerSilenced = false;
    s.buzzerD5AutoMode = true;
    stopD5Buzzer();
    Serial.println("[ACK] D5_AUTO restored.");
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
    return true;
  }
  return false;
}

static bool handleOledCommand(const String& cmd, uint32_t now, long warmupRemSec, long countdownRemSec) {
  auto& s = fw();
  if (cmd == "OLED_OFF") {
    s.oledEnabled = false;
    if (s.oledOk) {
      oled().ssd1306_command(SSD1306_DISPLAYOFF);
    }
  } else if (cmd == "OLED_ON") {
    s.oledEnabled = true;
    s.oledNeedsRedraw = true;
    if (s.oledOk) {
      oled().ssd1306_command(SSD1306_DISPLAYON);
    }
  } else if (cmd == "OLED_PREV") {
    s.oledAutoCycle = false;
    s.currentPage = static_cast<uint8_t>((s.currentPage + OLED_PAGE_COUNT - 1) % OLED_PAGE_COUNT);
    s.oledNeedsRedraw = true;
  } else if (cmd == "OLED_NEXT") {
    s.oledAutoCycle = false;
    s.currentPage = static_cast<uint8_t>((s.currentPage + 1) % OLED_PAGE_COUNT);
    s.oledNeedsRedraw = true;
  } else if (cmd == "OLED_AUTO") {
    s.oledAutoCycle = true;
    s.oledNeedsRedraw = true;
  } else if (cmd.startsWith("OLED_PAGE_") && cmd.length() == 11) {
    const int pageIdx = cmd.charAt(10) - '0';
    if (pageIdx < 0 || pageIdx >= OLED_PAGE_COUNT) {
      return false;
    }
    s.oledAutoCycle = false;
    s.currentPage = static_cast<uint8_t>(pageIdx);
    s.oledNeedsRedraw = true;
  } else {
    return false;
  }
  emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
  return true;
}

static void handleHostSyncCommand(const String& payload) {
  const int c1 = payload.indexOf(',');
  const int c2 = payload.indexOf(',', c1 + 1);
  const int c3 = payload.indexOf(',', c2 + 1);
  const int c4 = payload.indexOf(',', c3 + 1);
  if (c1 <= 0 || c2 <= c1 || c3 <= c2 || c4 <= c3) {
    return;
  }

  auto& s = fw();
  s.hostFanCmdOn = (payload.substring(0, c1).toInt() != 0);
  s.hostFanLocked = (payload.substring(c1 + 1, c2).toInt() != 0);
  s.hostUnoOnline = (payload.substring(c2 + 1, c3).toInt() != 0);
  s.hostEmergency = (payload.substring(c3 + 1, c4).toInt() != 0);
  s.hostJarvisStatus = payload.substring(c4 + 1);
  s.hostJarvisStatus.trim();
  if (s.hostJarvisStatus.length() == 0) {
    s.hostJarvisStatus = "STANDBY";
  }
  if (s.currentPage >= 3) {
    s.oledNeedsRedraw = true;
  }
}

static bool handleTriLedChannelCmd(
  const String& cmd,
  const TriLedCmdSpec& spec,
  LedChannelState& ch,
  bool respectRedAlert,
  uint32_t now,
  long warmupRemSec,
  long countdownRemSec
) {
  auto& s = fw();
  const bool blocked = respectRedAlert && isRedAlertActive();

  if (cmd == spec.onCmd || cmd == spec.ackPrefix || cmd == spec.offCmd) {
    const bool turnOn = (cmd != spec.offCmd);
    s.ledSeqActive = false;
    if (!blocked) {
      ch.mode = turnOn ? MODE_ON : MODE_OFF;
      ch.manualOn = turnOn;
    }
    Serial.printf("[ACK] %s_%s\n", spec.ackPrefix, turnOn ? MODE_ON : MODE_OFF);
  } else if (cmd == spec.autoCmd) {
    s.ledSeqActive = false;
    ch.mode = MODE_AUTO;
    Serial.printf("[ACK] %s_AUTO\n", spec.ackPrefix);
  } else if (cmd == spec.blinkCmd) {
    s.ledSeqActive = false;
    if (!blocked) {
      ch.mode = MODE_BLINK;
      ch.blinkState = true;
    }
    Serial.printf("[ACK] %s_BLINK\n", spec.ackPrefix);
  } else if (cmd == spec.testCmd || cmd == spec.altTestCmd) {
    s.ledSeqActive = false;
    if (!blocked) {
      if (ch.mode != MODE_TEST) {
        ch.prevMode = ch.mode;
      }
      ch.mode = MODE_TEST;
      ch.testUntilMs = now + LED_TEST_MS;
    }
    Serial.printf("[ACK] %s_TEST\n", spec.ackPrefix);
  } else {
    return false;
  }

  updateTriLedAuto(now);
  s.oledNeedsRedraw = true;
  emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
  return true;
}

static bool handleBulkLedCommand(const String& cmd, uint32_t now, long warmupRemSec, long countdownRemSec) {
  auto& s = fw();
  if (cmd == "LED_TEST_SEQUENCE") {
    if (!isRedAlertActive()) {
      s.greenLedState.prevMode = s.greenLedState.mode;
      s.yellowLedState.prevMode = s.yellowLedState.mode;
      s.redLedState.prevMode = s.redLedState.mode;
      s.ledSeqActive = true;
      s.ledSeqStep = 0;
      s.ledSeqStepMs = now;
    }
    updateTriLedAuto(now);
    s.oledNeedsRedraw = true;
    Serial.println("[ACK] LED_TEST_SEQUENCE");
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
    return true;
  }
  if (cmd == "LED_ALL_ON" || cmd == "LED_ALL_OFF") {
    const bool turnOn = (cmd == "LED_ALL_ON");
    s.ledSeqActive = false;
    s.greenLedState.mode = turnOn ? MODE_ON : MODE_OFF;
    s.greenLedState.manualOn = turnOn;
    s.yellowLedState.mode = turnOn ? MODE_ON : MODE_OFF;
    s.yellowLedState.manualOn = turnOn;
    s.lightAutoMode = false;
    s.offTimerActive = false;
    setLed(turnOn);
    if (!isRedAlertActive()) {
      s.redLedState.mode = turnOn ? MODE_ON : MODE_OFF;
      s.redLedState.manualOn = turnOn;
    }
    updateTriLedAuto(now);
    s.oledNeedsRedraw = true;
    Serial.println(turnOn ? "[ACK] LED_ALL_ON" : "[ACK] LED_ALL_OFF");
    emitJsonTelemetry(now, warmupRemSec, 0);
    return true;
  }
  if (cmd == "LED_AUTO" || cmd == "LED_ALL_AUTO") {
    s.ledSeqActive = false;
    s.greenLedState.mode = MODE_AUTO;
    s.yellowLedState.mode = MODE_AUTO;
    s.redLedState.mode = MODE_AUTO;
    s.lightAutoMode = true;
    syncYellowAutoHardware(now);
    updateTriLedAuto(now);
    s.oledNeedsRedraw = true;
    Serial.println("[ACK] LED_ALL_AUTO");
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
    return true;
  }
  return false;
}

static void handleSerialCommand(const String& rawCmd, uint32_t now, long warmupRemSec, long countdownRemSec) {
  String cmd = rawCmd;
  cmd.trim();
  cmd.toUpperCase();
  if (cmd.length() == 0) {
    return;
  }

  if (cmd == "STATUS") {
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
    return;
  }
  if (cmd.startsWith("HOST_SYNC:")) {
    handleHostSyncCommand(cmd.substring(10));
    return;
  }
  if (handleLightAndYellowCommand(cmd, now, warmupRemSec, countdownRemSec)) {
    return;
  }
  if (handleBuzzerCommand(cmd, now, warmupRemSec, countdownRemSec)) {
    return;
  }
  if (handleOledCommand(cmd, now, warmupRemSec, countdownRemSec)) {
    return;
  }
  auto& s = fw();
  if (handleTriLedChannelCmd(cmd, GREEN_LED_CMD_SPEC, s.greenLedState, false, now, warmupRemSec, countdownRemSec)) {
    return;
  }
  if (handleTriLedChannelCmd(cmd, RED_LED_CMD_SPEC, s.redLedState, true, now, warmupRemSec, countdownRemSec)) {
    return;
  }
  static_cast<void>(handleBulkLedCommand(cmd, now, warmupRemSec, countdownRemSec));
}

static void drawHeader(const char* rightTag) {
  auto& disp = oled();
  disp.fillRoundRect(0, 0, SCREEN_WIDTH, 13, 3, SSD1306_WHITE);
  disp.setTextColor(SSD1306_BLACK);
  disp.setTextSize(1);
  disp.setCursor(5, 3);
  disp.print("JARVIS AI");
  disp.setCursor(74, 3);
  disp.print(rightTag);
  disp.setTextColor(SSD1306_WHITE);
}

static void renderOledPageEnv() {
  drawHeader("1/5 ENV");
  const auto& s = fw();
  auto& disp = oled();
  if (!s.dhtValid) {
    disp.drawRoundRect(0, 17, SCREEN_WIDTH, 46, 4, SSD1306_WHITE);
    disp.setTextSize(1);
    disp.setCursor(12, 27);
    disp.print("DHT22 SENSOR ERROR");
    disp.setCursor(12, 41);
    disp.print("Check GPIO4 wiring");
    return;
  }
  disp.drawBitmap(4, 18, ICON_THERM_12x12.data(), 12, 12, SSD1306_WHITE);
  disp.setTextSize(1);
  disp.setCursor(20, 21);
  disp.print("TEMP");
  disp.setTextSize(2);
  disp.setCursor(52, 17);
  disp.printf("%.1f", s.tempC);
  const int degX = disp.getCursorX() + 3;
  disp.drawCircle(degX, 19, 2, SSD1306_WHITE);
  disp.setCursor(degX + 5, 17);
  disp.print("C");

  disp.drawLine(4, 38, 123, 38, SSD1306_WHITE);

  disp.drawBitmap(4, 43, ICON_DROP_12x12.data(), 12, 12, SSD1306_WHITE);
  disp.setTextSize(1);
  disp.setCursor(20, 46);
  disp.print("HUM");
  disp.setTextSize(2);
  disp.setCursor(52, 42);
  disp.printf("%.1f%%", s.humPct);
}

static void drawAirTrendGraph() {
  const auto& s = fw();
  auto& disp = oled();
  disp.drawRect(2, 35, 124, 28, SSD1306_WHITE);
  if (s.mqTrendCount < 2) {
    return;
  }
  const auto mm = std::minmax_element(s.mqTrend.begin(), s.mqTrend.begin() + s.mqTrendCount);
  int minV = *mm.first;
  int maxV = *mm.second;
  if ((maxV - minV) < 40) {
    const int mid = (maxV + minV) / 2;
    minV = std::max(0, mid - 20);
    maxV = std::min(4095, mid + 20);
  }
  const int span = std::max(1, maxV - minV);
  for (uint8_t i = 1; i < s.mqTrendCount; i++) {
    const int x0 = 4 + ((i - 1) * 119) / (MQ_TREND_POINTS - 1);
    const int x1 = 4 + (i * 119) / (MQ_TREND_POINTS - 1);
    const int y0 = 60 - ((s.mqTrend[i - 1] - minV) * 23) / span;
    const int y1 = 60 - ((s.mqTrend[i] - minV) * 23) / span;
    disp.drawLine(x0, y0, x1, y1, SSD1306_WHITE);
  }
}

static void renderOledPageAir() {
  drawHeader("2/5 AIR");
  const auto& s = fw();
  auto& disp = oled();
  disp.setTextSize(1);
  disp.setCursor(2, 15);
  disp.printf("135:%4d %4lumV", s.mq135State.rawLatest, static_cast<unsigned long>(s.mq135State.mvLatest));
  disp.setCursor(96, 15);
  if (s.mq135State.persistentZero) {
    disp.print("ZERO");
  } else if (s.mq135State.saturated) {
    disp.print("SAT");
  } else if (!s.mqWarmupDone) {
    disp.print("WARM");
  } else {
    disp.print("UNCAL");
  }

  disp.setCursor(2, 25);
#if !MQ2_ENABLED
  disp.print("MQ2: NOT CONNECTED");
#else
  if (s.mq2State.persistentZero) {
    disp.printf("MQ2:%4d ZERO/UNPLUG", s.mq2State.rawLatest);
  } else if (s.mq2State.saturated) {
    disp.printf("MQ2:%4d SATURATED", s.mq2State.rawLatest);
  } else {
    disp.printf("MQ2:%4d %4lumV UNCAL", s.mq2State.rawLatest, static_cast<unsigned long>(s.mq2State.mvLatest));
  }
#endif

  drawAirTrendGraph();
}

static void renderOledPageMotion(long warmupRemSec, long countdownRemSec) {
  drawHeader("3/5 MOT");
  const auto& s = fw();
  auto& disp = oled();
  disp.drawBitmap(4, 17, ICON_MOTION_12x12.data(), 12, 12, SSD1306_WHITE);
  disp.setTextSize(1);
  disp.setCursor(20, 19);
  if (!s.pirReady) {
    disp.printf("PIR WARMUP: %lds", warmupRemSec);
  } else if (s.pirRaw == HIGH) {
    disp.print("MOTION: DETECTED");
  } else {
    disp.print("MOTION: CLEAR");
  }

  disp.drawLine(4, 31, 123, 31, SSD1306_WHITE);

  const auto& bulbIcon = s.ledOn ? ICON_BULB_ON_12x12 : ICON_BULB_OFF_12x12;
  disp.drawBitmap(4, 35, bulbIcon.data(), 12, 12, SSD1306_WHITE);
  disp.setCursor(20, 36);
  disp.printf("LED:%s (%s)", getActiveLedLabel(), s.lightAutoMode ? MODE_AUTO : "MAN");

  disp.setCursor(20, 48);
  if (!s.pirReady) {
    disp.print("AUTO OFF: WARMING");
  } else if (s.pirRaw == HIGH && s.ledOn) {
    disp.print("AUTO OFF: ACTIVE");
  } else if (s.ledOn && s.offTimerActive) {
    disp.printf("AUTO OFF IN: %2lds", countdownRemSec);
  } else {
    disp.print("AUTO OFF: IDLE");
  }
}

static void renderOledPageFan() {
  drawHeader("4/5 FAN");
  const auto& s = fw();
  auto& disp = oled();
  disp.setTextSize(1);
  disp.setCursor(4, 18);
  disp.print("UNO BRIDGE: ");
  disp.print(s.hostUnoOnline ? "ONLINE" : LABEL_OFFLINE);

  disp.drawLine(4, 30, 123, 30, SSD1306_WHITE);

  disp.setCursor(4, 35);
  disp.print("FAN CMD : ");
  if (!s.hostUnoOnline) {
    disp.print(LABEL_OFFLINE);
  } else if (s.hostFanLocked) {
    disp.print("LOCKED OFF");
  } else {
    disp.print(s.hostFanCmdOn ? "ON (CMD)" : "OFF (CMD)");
  }

  disp.setCursor(4, 49);
  disp.print(s.hostFanLocked ? "RELAY: 12V SAFETY LOCK" : "FB: COMMANDED ONLY");
}

static void renderOledPageSys() {
  drawHeader("5/5 SYS");
  const auto& s = fw();
  auto& disp = oled();
  disp.setTextSize(1);
  disp.setCursor(4, 18);
  disp.print("JARVIS: ");
  disp.print(s.hostJarvisStatus.substring(0, 12));

  disp.setCursor(4, 30);
  disp.print("MODE  : HARDWARE USB");

  disp.setCursor(4, 42);
  disp.print("BUZ   : ESP32 D5");

  disp.setCursor(4, 54);
  disp.printf("UPTIME: %lus", static_cast<unsigned long>(millis() / 1000UL));
}

static uint32_t computeOledSignature(long warmupRemSec, long countdownRemSec) {
  const auto& s = fw();
#if MQ2_ENABLED
  const uint32_t mq2Sig = static_cast<uint32_t>(s.mq2State.rawLatest & 0x7F);
#else
  constexpr uint32_t mq2Sig = 0;
#endif
  uint32_t sig = (static_cast<uint32_t>(s.currentPage) << 28)
    ^ (static_cast<uint32_t>(s.pirRaw ? 1 : 0) << 27)
    ^ (static_cast<uint32_t>(s.ledOn ? 1 : 0) << 26)
    ^ (static_cast<uint32_t>(s.lightAutoMode ? 1 : 0) << 25)
    ^ (static_cast<uint32_t>(s.pirReady ? 1 : 0) << 24)
    ^ (static_cast<uint32_t>(s.ledGreenOn ? 1 : 0) << 23)
    ^ (static_cast<uint32_t>(s.ledRedOn ? 1 : 0) << 22)
    ^ (static_cast<uint32_t>(s.hostFanCmdOn ? 1 : 0) << 21)
    ^ (static_cast<uint32_t>(s.hostFanLocked ? 1 : 0) << 20)
    ^ (static_cast<uint32_t>(s.hostUnoOnline ? 1 : 0) << 19)
    ^ (static_cast<uint32_t>(warmupRemSec) << 13)
    ^ (static_cast<uint32_t>(countdownRemSec) << 8)
    ^ static_cast<uint32_t>(static_cast<int>(std::lround(s.mq135State.filteredAdc)) & 0xFF)
    ^ mq2Sig;
  if (s.currentPage == 4) {
    sig ^= (millis() / 1000UL);
  }
  return sig;
}

static void renderOledIfChanged(long warmupRemSec, long countdownRemSec) {
  auto& s = fw();
  if (!s.oledOk) {
    return;
  }

  const uint32_t sig = computeOledSignature(warmupRemSec, countdownRemSec);
  if (!s.oledNeedsRedraw && sig == s.oledLastSignature) {
    return;
  }
  s.oledLastSignature = sig;
  s.oledNeedsRedraw = false;

  auto& disp = oled();
  disp.clearDisplay();
  switch (s.currentPage) {
    case 0:
      renderOledPageEnv();
      break;
    case 1:
      renderOledPageAir();
      break;
    case 2:
      renderOledPageMotion(warmupRemSec, countdownRemSec);
      break;
    case 3:
      renderOledPageFan();
      break;
    default:
      renderOledPageSys();
      break;
  }
  disp.display();
}

static long updatePirAndLightingAuto(uint32_t now, long& warmupRemOut) {
  auto& s = fw();
  s.pirRaw = digitalRead(PIR_PIN);
  warmupRemOut = 0;
  if (!s.pirReady) {
    const uint32_t elapsed = now - s.warmupStartMs;
    if (elapsed >= PIR_WARMUP_MS) {
      s.pirReady = true;
      s.prevPirRaw = s.pirRaw;
      s.oledNeedsRedraw = true;
    } else {
      warmupRemOut = static_cast<long>((PIR_WARMUP_MS - elapsed + 999UL) / 1000UL);
      if (s.lightAutoMode) {
        setLed(false);
        s.offTimerActive = false;
      }
      return 0;
    }
  }

  if (s.pirRaw != s.prevPirRaw) {
    s.prevPirRaw = s.pirRaw;
    s.oledNeedsRedraw = true;
  }
  if (!s.lightAutoMode) {
    return 0;
  }

  if (s.pirRaw == HIGH) {
    if (!s.ledOn) {
      setLed(true);
      s.oledNeedsRedraw = true;
    }
    if (s.offTimerActive) {
      s.offTimerActive = false;
      s.oledNeedsRedraw = true;
    }
    return 0;
  }

  if (s.ledOn && !s.offTimerActive) {
    s.offTimerActive = true;
    s.offTimerStartMs = now;
    s.oledNeedsRedraw = true;
  }
  if (!s.ledOn || !s.offTimerActive) {
    return 0;
  }

  const uint32_t lowElapsed = now - s.offTimerStartMs;
  if (lowElapsed >= LIGHT_AUTO_OFF_MS) {
    s.offTimerActive = false;
    setLed(false);
    s.oledNeedsRedraw = true;
    return 0;
  }
  return static_cast<long>((LIGHT_AUTO_OFF_MS - lowElapsed + 999UL) / 1000UL);
}

static void pollSerialCommands(uint32_t now, long warmupRemSec, long countdownRemSec) {
  auto& s = fw();
  while (Serial.available() > 0) {
    const char ch = static_cast<char>(Serial.read());
    if (ch == '\n' || ch == '\r') {
      if (s.rxBuffer.length() > 0) {
        handleSerialCommand(s.rxBuffer, now, warmupRemSec, countdownRemSec);
        s.rxBuffer = "";
      }
    } else if (s.rxBuffer.length() < 64) {
      s.rxBuffer += ch;
    }
  }
}

static void setupHardware() {
  digitalWrite(LED_PIN, LOW);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_GREEN_PIN, LOW);
  pinMode(LED_GREEN_PIN, OUTPUT);
  digitalWrite(LED_RED_PIN, LOW);
  pinMode(LED_RED_PIN, OUTPUT);
  setTriLed(false, false, false);

  digitalWrite(BUZZER_PIN, LOW);
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, LOW);
  buzzerTurnOff(false);

  digitalWrite(BUZZER_D5_PIN, LOW);
  pinMode(BUZZER_D5_PIN, OUTPUT);
  digitalWrite(BUZZER_D5_PIN, LOW);

  pinMode(PIR_PIN, INPUT_PULLDOWN);
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);
  static_cast<void>(analogRead(MQ135_PIN));
#if MQ2_ENABLED
  static_cast<void>(analogRead(MQ2_PIN));
#endif

  Serial.begin(115200);
  delay(400);

  Wire.begin(OLED_SDA, OLED_SCL);
  Wire.setClock(I2C_FREQ_HZ);

  Serial.println();
  Serial.println("======================================================================");
  Serial.println("JARVIS AI — Phase 32 Clean ESP32 Serial Bridge");
  Serial.println("======================================================================");

  auto& s = fw();
  if (!oled().begin(SSD1306_SWITCHCAPVCC, OLED_ADDR, true, false)) {
    s.oledOk = false;
    Serial.println("[WARN] OLED SSD1306 init failed at 0x3C");
  } else {
    Wire.setClock(I2C_FREQ_HZ);
    s.oledOk = true;
    Serial.println("[OK] OLED SSD1306 128x64 ready at 0x3C (100 kHz)");
  }

  dhtSensor().begin();
  playStartupAnimation();

  const uint32_t now = millis();
  s.warmupStartMs = now;
  s.lastPageSwitchMs = now;
  s.lastDhtMs = 0;
  s.lastMqSampleMs = 0;
  s.lastMqTrendMs = 0;
  s.lastJsonMs = 0;
}

static void loopTick() {
  const uint32_t now = millis();
  auto& s = fw();

  readDhtNonBlocking(now);
  sampleMqSensorsNonBlocking(now);
  updateBuzzerNonBlocking(now);
  updateD5Beep3NonBlocking(now);

  long warmupRemSec = 0;
  const long countdownRemSec = updatePirAndLightingAuto(now, warmupRemSec);

  pollSerialCommands(now, warmupRemSec, countdownRemSec);
  updateTriLedAuto(now);
  const bool redAlertNow = isRedAlertActive();
  updateD5AutoAlarm(now, redAlertNow);

  if (s.oledEnabled && s.oledAutoCycle && (now - s.lastPageSwitchMs >= PAGE_SWITCH_MS)) {
    s.lastPageSwitchMs = now;
    s.currentPage = static_cast<uint8_t>((s.currentPage + 1) % OLED_PAGE_COUNT);
    s.oledNeedsRedraw = true;
  }
  if (s.oledEnabled) {
    renderOledIfChanged(warmupRemSec, countdownRemSec);
  }

  const bool alertChanged = (redAlertNow != s.prevRedAlertActive);
  if (alertChanged) {
    s.prevRedAlertActive = redAlertNow;
  }
  if (alertChanged || s.lastJsonMs == 0 || (now - s.lastJsonMs >= JSON_EMIT_MS)) {
    s.lastJsonMs = now;
    emitJsonTelemetry(now, warmupRemSec, countdownRemSec);
  }
}

}  // namespace jarvis

void setup() {
  jarvis::setupHardware();
}

void loop() {
  jarvis::loopTick();
}
