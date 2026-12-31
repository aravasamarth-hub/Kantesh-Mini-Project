#ifndef SMARTROOM_CONFIG_H
#define SMARTROOM_CONFIG_H

// ============================================================================
// NOVA AI — SmartRoom AI ESP32 Firmware Configuration
// ============================================================================

// SAFETY GATE:
// Keep ACTUATORS_VERIFIED = false until you have physically verified:
//   1. ESP32 pinout labels
//   2. LED 220-330 ohm series resistor
//   3. Relay trigger polarity (Active-LOW vs Active-HIGH) & 12V isolation
//   4. MQ-series 5V->3.3V voltage divider on verified GPIO32
#define ACTUATORS_VERIFIED false

// Wi-Fi Credentials (replace with your local Wi-Fi router or hotspot)
#define WIFI_SSID     "YOUR_WIFI_SSID"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"

// Optional shared secret header (X-API-Key) matching ESP32_API_TOKEN in .env
#define API_AUTH_TOKEN ""

// Provisional GPIO Allocation (verify against your board silkscreen!)
#define PIN_LED         23
#define PIN_OLED_SDA    21
#define PIN_OLED_SCL    22
#define PIN_DHT         4
#define PIN_MQ_ADC      32
#define PIN_PIR         27
#define PIN_SOUND       35
#define PIN_FAN_RELAY   26
#define PIN_BUZZER      25
#define PIN_AUX_RELAY   33

// Sensor & Relay Configuration
#define DHT_MODEL              DHT22   // Verified physical DHT22 sensor
#define RELAY_ACTIVE_LOW       true    // Configurable relay polarity
#define OLED_I2C_ADDRESS       0x3C    // Verify with 07_oled_i2c_test.ino
#define ENABLE_OLED_DISPLAY    true

// Timing & Watchdog
#define SENSOR_READ_INTERVAL_MS  2000UL
#define OLED_UPDATE_INTERVAL_MS  1500UL
#define WIFI_RETRY_INTERVAL_MS   10000UL
#define WDT_TIMEOUT_SECONDS      15

// Default Standalone Automation Thresholds (also updatable via HTTP /api/config)
#define DEFAULT_GAS_THRESH_PCT   45.0f
#define DEFAULT_GAS_HYST_PCT     8.0f
#define DEFAULT_TEMP_THRESH_C    30.0f
#define DEFAULT_TEMP_HYST_C      1.5f
#define DEFAULT_LIGHT_TIMEOUT_MS 45000UL
#define CLAP_DEBOUNCE_MS         800UL

#endif // SMARTROOM_CONFIG_H
