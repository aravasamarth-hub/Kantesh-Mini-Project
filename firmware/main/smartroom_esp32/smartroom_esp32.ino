/*
 * NOVA AI — SmartRoom AI
 * Modular ESP32-WROOM-32 Local Automation & HTTP API Firmware
 *
 * Capabilities:
 *   - Non-blocking sensor polling (DHT, MQ relative ADC, PIR, Sound)
 *   - Exponential moving average smoothing for MQ gas readings
 *   - Local automation with hysteresis (continues running without laptop/internet)
 *   - Sensor failure detection (NaN / out-of-range checks)
 *   - Safe startup states + hardware watchdog (esp_task_wdt)
 *   - Local HTTP JSON API (/api/status, /api/control, /api/config)
 *   - Configurable relay polarity & safety gate (ACTUATORS_VERIFIED)
 *
 * Required Libraries (install via Arduino CLI/IDE before compiling full main):
 *   - "DHT sensor library" by Adafruit
 *   - "Adafruit Unified Sensor"
 *   - "Adafruit SSD1306" + "Adafruit GFX Library" (when ENABLE_OLED_DISPLAY == true)
 *   - "ArduinoJson" by Benoit Blanchon (v7+)
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <Wire.h>
#include <esp_task_wdt.h>
#include <DHT.h>
#include <ArduinoJson.h>

#include "config.h"

#if ENABLE_OLED_DISPLAY
  #include <Adafruit_GFX.h>
  #include <Adafruit_SSD1306.h>
  Adafruit_SSD1306 display(128, 64, &Wire, -1);
  bool oledReady = false;
#endif

DHT dht(PIN_DHT, DHT_MODEL);
WebServer server(80);

// System & Sensor State
struct RoomState {
  float temperatureC = NAN;
  float humidityPct = NAN;
  bool dhtOk = false;

  int gasRaw = -1;
  float gasSmoothRaw = 0.0f;
  float gasRelativePct = 0.0f;
  bool gasInitialized = false;
  bool gasOk = false;

  bool motionDetected = false;
  bool soundTriggered = false;

  bool fanOn = false;
  bool lightOn = false;
  bool buzzerOn = false;
  bool autoMode = true;

  bool gasVentLatch = false;
  bool tempFanLatch = false;

  unsigned long lastMotionMs = 0;
  unsigned long lastClapMs = 0;
};

struct AutomationConfig {
  float gasThresholdPct = DEFAULT_GAS_THRESH_PCT;
  float gasHysteresisPct = DEFAULT_GAS_HYST_PCT;
  float tempThresholdC = DEFAULT_TEMP_THRESH_C;
  float tempHysteresisC = DEFAULT_TEMP_HYST_C;
  unsigned long lightTimeoutMs = DEFAULT_LIGHT_TIMEOUT_MS;
  bool gasVentEnabled = true;
  bool tempFanEnabled = true;
  bool motionLightEnabled = true;
  bool clapLightEnabled = true;
  bool buzzerEnabled = true;
};

RoomState room;
AutomationConfig cfg;

unsigned long lastSensorMs = 0;
unsigned long lastOledMs = 0;
unsigned long lastWifiAttemptMs = 0;

void writeRelayPin(int pin, bool on) {
  if (!ACTUATORS_VERIFIED) {
    // Keep unverified relays strictly OFF
    digitalWrite(pin, RELAY_ACTIVE_LOW ? HIGH : LOW);
    return;
  }
  if (RELAY_ACTIVE_LOW) {
    digitalWrite(pin, on ? LOW : HIGH);
  } else {
    digitalWrite(pin, on ? HIGH : LOW);
  }
}

void applyActuators() {
  if (!ACTUATORS_VERIFIED) {
    digitalWrite(PIN_LED, LOW);
    digitalWrite(PIN_BUZZER, LOW);
    writeRelayPin(PIN_FAN_RELAY, false);
    writeRelayPin(PIN_AUX_RELAY, false);
    return;
  }
  digitalWrite(PIN_LED, room.lightOn ? HIGH : LOW);
  digitalWrite(PIN_BUZZER, room.buzzerOn ? HIGH : LOW);
  writeRelayPin(PIN_FAN_RELAY, room.fanOn);
  writeRelayPin(PIN_AUX_RELAY, false); // Auxiliary relay stays OFF unless explicitly assigned
}

bool checkApiAuth() {
  if (strlen(API_AUTH_TOKEN) == 0) {
    return true;
  }
  if (!server.hasHeader("X-API-Key")) {
    server.send(401, "application/json", "{\"error\":\"Missing X-API-Key\"}");
    return false;
  }
  if (server.header("X-API-Key") != String(API_AUTH_TOKEN)) {
    server.send(403, "application/json", "{\"error\":\"Invalid X-API-Key\"}");
    return false;
  }
  return true;
}

void readSensors() {
  // 1. DHT Temperature & Humidity with validation
  float t = dht.readTemperature();
  float h = dht.readHumidity();
  if (isnan(t) || isnan(h) || t < -20.0f || t > 80.0f || h < 0.0f || h > 100.0f) {
    room.dhtOk = false;
    room.temperatureC = NAN;
    room.humidityPct = NAN;
  } else {
    room.dhtOk = true;
    room.temperatureC = t;
    room.humidityPct = h;
  }

  // 2. MQ Gas Sensor (12-bit ADC1 on GPIO34) with smoothing
  long sum = 0;
  for (int i = 0; i < 8; i++) {
    sum += analogRead(PIN_MQ_ADC);
  }
  int raw = (int)(sum / 8);
  if (raw < 0 || raw > 4095) {
    room.gasOk = false;
    room.gasRaw = -1;
  } else {
    room.gasOk = true;
    room.gasRaw = raw;
    if (!room.gasInitialized) {
      room.gasSmoothRaw = (float)raw;
      room.gasInitialized = true;
    } else {
      room.gasSmoothRaw = (0.3f * (float)raw) + (0.7f * room.gasSmoothRaw);
    }
    room.gasRelativePct = (room.gasSmoothRaw / 4095.0f) * 100.0f;
  }

  // 3. PIR Motion
  room.motionDetected = (digitalRead(PIN_PIR) == HIGH);
  if (room.motionDetected) {
    room.lastMotionMs = millis();
  }
}

void checkClapInputNonBlocking() {
  unsigned long now = millis();
  if (digitalRead(PIN_SOUND) == HIGH && (now - room.lastClapMs >= CLAP_DEBOUNCE_MS)) {
    room.lastClapMs = now;
    room.soundTriggered = true;
    if (room.autoMode && cfg.clapLightEnabled) {
      room.lightOn = !room.lightOn;
      if (room.lightOn) {
        room.lastMotionMs = now;
      }
      applyActuators();
    }
  }
}

void runLocalAutomation() {
  if (!room.autoMode) {
    room.buzzerOn = false;
    applyActuators();
    return;
  }

  unsigned long now = millis();

  // Gas ventilation with hysteresis
  if (cfg.gasVentEnabled && room.gasOk) {
    if (room.gasRelativePct >= cfg.gasThresholdPct) {
      room.gasVentLatch = true;
    } else if (room.gasRelativePct <= (cfg.gasThresholdPct - cfg.gasHysteresisPct)) {
      room.gasVentLatch = false;
    }
  } else {
    room.gasVentLatch = false;
  }

  // Temperature fan control with hysteresis
  if (cfg.tempFanEnabled && room.dhtOk) {
    if (room.temperatureC >= cfg.tempThresholdC) {
      room.tempFanLatch = true;
    } else if (room.temperatureC <= (cfg.tempThresholdC - cfg.tempHysteresisC)) {
      room.tempFanLatch = false;
    }
  } else {
    room.tempFanLatch = false;
  }

  room.fanOn = (room.gasVentLatch || room.tempFanLatch);
  room.buzzerOn = (room.gasVentLatch && cfg.buzzerEnabled);

  // Motion-based lighting with automatic timeout
  if (cfg.motionLightEnabled) {
    if (room.motionDetected) {
      room.lightOn = true;
    } else if (room.lightOn && (now - room.lastMotionMs >= cfg.lightTimeoutMs)) {
      room.lightOn = false;
    }
  }

  applyActuators();
}

void handleStatus() {
  if (!checkApiAuth()) return;

  JsonDocument doc;
  if (room.dhtOk) {
    doc["temperature_c"] = serialized(String(room.temperatureC, 2));
    doc["humidity_pct"] = serialized(String(room.humidityPct, 2));
  } else {
    doc["temperature_c"] = nullptr;
    doc["humidity_pct"] = nullptr;
  }

  if (room.gasOk) {
    doc["gas_raw"] = (int)room.gasSmoothRaw;
    doc["gas_relative_pct"] = serialized(String(room.gasRelativePct, 1));
  } else {
    doc["gas_raw"] = nullptr;
    doc["gas_relative_pct"] = nullptr;
  }

  doc["motion_detected"] = room.motionDetected;
  doc["sound_detected"] = room.soundTriggered;
  doc["fan_on"] = room.fanOn;
  doc["light_on"] = room.lightOn;
  doc["buzzer_on"] = room.buzzerOn;
  doc["auto_mode"] = room.autoMode;
  doc["actuators_verified"] = ACTUATORS_VERIFIED;
  doc["uptime_ms"] = millis();

  room.soundTriggered = false;

  String out;
  serializeJson(doc, out);
  server.send(200, "application/json", out);
}

void handleControl() {
  if (!checkApiAuth()) return;
  if (!server.hasArg("plain")) {
    server.send(400, "application/json", "{\"error\":\"Missing JSON body\"}");
    return;
  }

  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, server.arg("plain"));
  if (err) {
    server.send(400, "application/json", "{\"error\":\"Invalid JSON\"}");
    return;
  }

  String device = doc["device"] | "";
  bool state = doc["state"] | false;

  if (device == "fan") {
    room.autoMode = false;
    room.fanOn = state;
  } else if (device == "light") {
    room.autoMode = false;
    room.lightOn = state;
  } else if (device == "buzzer") {
    room.buzzerOn = state;
  } else if (device == "auto_mode") {
    room.autoMode = state;
  } else {
    server.send(400, "application/json", "{\"error\":\"Unknown device\"}");
    return;
  }

  applyActuators();
  handleStatus();
}

void handleConfig() {
  if (!checkApiAuth()) return;
  if (!server.hasArg("plain")) {
    server.send(400, "application/json", "{\"error\":\"Missing JSON body\"}");
    return;
  }

  JsonDocument doc;
  if (deserializeJson(doc, server.arg("plain"))) {
    server.send(400, "application/json", "{\"error\":\"Invalid JSON\"}");
    return;
  }

  if (doc["gas_threshold_pct"].is<float>()) cfg.gasThresholdPct = doc["gas_threshold_pct"].as<float>();
  if (doc["temp_threshold_c"].is<float>()) cfg.tempThresholdC = doc["temp_threshold_c"].as<float>();
  if (doc["light_timeout_seconds"].is<unsigned long>()) {
    cfg.lightTimeoutMs = doc["light_timeout_seconds"].as<unsigned long>() * 1000UL;
  }

  server.send(200, "application/json", "{\"updated\":true}");
}

void updateOled() {
#if ENABLE_OLED_DISPLAY
  if (!oledReady) return;
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(0, 0);
  display.printf("JARVIS AI | %s\n", WiFi.status() == WL_CONNECTED ? "WiFi OK" : "Offline");
  display.println("---------------------");
  if (room.dhtOk) {
    display.printf("Temp: %.1f C  Hum: %.0f%%\n", room.temperatureC, room.humidityPct);
  } else {
    display.println("DHT : SENSOR FAULT");
  }
  if (room.gasOk) {
    display.printf("Gas(rel): %.1f%%\n", room.gasRelativePct);
  } else {
    display.println("Gas : SENSOR FAULT");
  }
  display.printf("Motion: %s\n", room.motionDetected ? "YES" : "NO");
  display.printf("Fan:%s Light:%s\n", room.fanOn ? "ON" : "OFF", room.lightOn ? "ON" : "OFF");
  display.printf("Mode: %s\n", room.autoMode ? "AUTO" : "MANUAL");
  display.display();
#endif
}

void maintainWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  unsigned long now = millis();
  if (now - lastWifiAttemptMs >= WIFI_RETRY_INTERVAL_MS) {
    lastWifiAttemptMs = now;
    Serial.println("[WiFi] Attempting connection...");
    WiFi.disconnect();
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  }
}

void setup() {
  Serial.begin(115200);
  delay(300);

  // Safe startup states BEFORE setting OUTPUT mode where applicable
  digitalWrite(PIN_LED, LOW);
  digitalWrite(PIN_BUZZER, LOW);
  writeRelayPin(PIN_FAN_RELAY, false);
  writeRelayPin(PIN_AUX_RELAY, false);

  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);
  pinMode(PIN_FAN_RELAY, OUTPUT);
  pinMode(PIN_AUX_RELAY, OUTPUT);
  pinMode(PIN_PIR, INPUT);
  pinMode(PIN_SOUND, INPUT);
  analogReadResolution(12);

  applyActuators();
  dht.begin();

#if ENABLE_OLED_DISPLAY
  Wire.begin(PIN_OLED_SDA, PIN_OLED_SCL);
  if (display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDRESS)) {
    oledReady = true;
    display.clearDisplay();
    display.setTextSize(1);
    display.setTextColor(SSD1306_WHITE);
    display.setCursor(0, 0);
    display.println("JARVIS AI Booting...");
    display.display();
  } else {
    Serial.println("[WARN] OLED not found at configured I2C address.");
  }
#endif

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  const char* headerKeys[] = {"X-API-Key"};
  server.collectHeaders(headerKeys, 1);
  server.on("/api/status", HTTP_GET, handleStatus);
  server.on("/api/control", HTTP_POST, handleControl);
  server.on("/api/config", HTTP_POST, handleConfig);
  server.begin();

  // Hardware Watchdog recovery
  esp_task_wdt_config_t wdtCfg = {
      .timeout_ms = WDT_TIMEOUT_SECONDS * 1000,
      .idle_core_mask = 0,
      .trigger_panic = true,
  };
  esp_task_wdt_reconfigure(&wdtCfg);
  esp_task_wdt_add(NULL);

  Serial.println("JARVIS AI ESP32 Firmware Ready.");
  Serial.printf("ACTUATORS_VERIFIED = %s\n", ACTUATORS_VERIFIED ? "true" : "false (SAFE DRY MODE)");
}

void loop() {
  esp_task_wdt_reset();
  maintainWifi();
  server.handleClient();
  checkClapInputNonBlocking();

  unsigned long now = millis();
  if (now - lastSensorMs >= SENSOR_READ_INTERVAL_MS) {
    lastSensorMs = now;
    readSensors();
    runLocalAutomation();
  }

  if (now - lastOledMs >= OLED_UPDATE_INTERVAL_MS) {
    lastOledMs = now;
    updateOled();
  }
}
