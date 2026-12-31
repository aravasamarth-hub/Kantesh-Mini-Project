/*
 * NOVA AI — SmartRoom AI
 * Combined Hardware Display: 08_nova_environment_display.ino
 *
 * Connected Hardware:
 *   - ESP32 DevKit V1
 *   - DHT22 on GPIO4 (VCC -> 3V3, OUT -> GPIO4, GND -> GND)
 *   - OLED SSD1306 128x64 at I2C 0x3C (SDA -> GPIO21, SCL -> GPIO22, 100 kHz)
 *
 * Safety:
 *   - Does NOT activate any relays, LEDs, buzzers, or other GPIO actuators.
 *   - Never generates simulated sensor values on error.
 */

#include <Arduino.h>
#include <Wire.h>
#include <DHT.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
#define OLED_RESET   -1
#define OLED_ADDR    0x3C
#define OLED_SDA     21
#define OLED_SCL     22
#define I2C_FREQ_HZ  100000UL

#define DHT_PIN      4
#define DHT_TYPE     DHT22
#define READ_INTERVAL_MS 2500UL
#define STARTUP_ANIM_MS  3000UL

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);
DHT dht(DHT_PIN, DHT_TYPE);

bool oledOk = false;
unsigned long lastReadMs = 0;
unsigned long sampleCount = 0;

// 16x16 Thermometer Icon (MSB first)
static const unsigned char PROGMEM ICON_THERMOMETER_16x16[] = {
  0x03, 0x80, // ......###.......
  0x04, 0x40, // .....#...#......
  0x04, 0x40, // .....#...#......
  0x05, 0x40, // .....#.#.#......
  0x05, 0x40, // .....#.#.#......
  0x05, 0x40, // .....#.#.#......
  0x05, 0x40, // .....#.#.#......
  0x05, 0x40, // .....#.#.#......
  0x09, 0x20, // ....#..#..#.....
  0x13, 0x90, // ...#..###..#....
  0x17, 0xD0, // ...#.#####.#....
  0x17, 0xD0, // ...#.#####.#....
  0x13, 0x90, // ...#..###..#....
  0x08, 0x20, // ....#.....#.....
  0x07, 0xC0, // .....#####......
  0x00, 0x00  // ................
};

// 16x16 Water Droplet Icon (MSB first)
static const unsigned char PROGMEM ICON_DROPLET_16x16[] = {
  0x01, 0x00, // .......#........
  0x03, 0x80, // ......###.......
  0x03, 0x80, // ......###.......
  0x07, 0xC0, // .....#####......
  0x0F, 0xE0, // ....#######.....
  0x0F, 0xE0, // ....#######.....
  0x1F, 0xF0, // ...#########....
  0x1D, 0xF0, // ...###.#####....
  0x39, 0xF8, // ..###..######...
  0x39, 0xF8, // ..###..######...
  0x39, 0xF8, // ..###..######...
  0x3F, 0xF8, // ..###########...
  0x1F, 0xF0, // ...#########....
  0x0F, 0xE0, // ....#######.....
  0x03, 0x80, // ......###.......
  0x00, 0x00  // ................
};

void playStartupAnimation() {
  if (!oledOk) return;
  const int steps = 30; // 30 * 100ms = 3000 ms (3 seconds)
  for (int i = 0; i <= steps; i++) {
    int pct = (i * 100) / steps;
    display.clearDisplay();
    display.drawRoundRect(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, 6, SSD1306_WHITE);

    // Animated NOVA AI orb ring
    int radius = 5 + (i % 4);
    display.drawCircle(20, 21, radius, SSD1306_WHITE);
    display.fillCircle(20, 21, 3, SSD1306_WHITE);

    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(2);
    display.setCursor(36, 13);
    display.print("NOVA AI");

    display.setTextSize(1);
    display.setCursor(22, 33);
    display.print("SmartRoom Env Boot");

    // Animated loading progress bar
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

void renderEnvironmentScreen(bool valid, float tempC, float humPct, unsigned long seq) {
  if (!oledOk) return;
  display.clearDisplay();

  // Header bar (y=0..13)
  display.fillRoundRect(0, 0, SCREEN_WIDTH, 14, 3, SSD1306_WHITE);
  display.setTextColor(SSD1306_BLACK);
  display.setTextSize(1);
  display.setCursor(6, 3);
  display.print("NOVA AI");
  display.setCursor(74, 3);
  display.printf(valid ? "DHT22 OK" : "ERR #%lu", seq);

  display.setTextColor(SSD1306_WHITE);

  if (!valid) {
    display.drawRoundRect(0, 17, SCREEN_WIDTH, 46, 4, SSD1306_WHITE);
    display.setTextSize(1);
    display.setCursor(10, 24);
    display.print("SENSOR READ ERROR!");
    display.setCursor(10, 36);
    display.print("Check DHT22 on GPIO4");
    display.setCursor(10, 48);
    display.print("No fake values shown");
    display.display();
    return;
  }

  // Row 1: Thermometer icon + TEMP + value (y=18..34)
  display.drawBitmap(4, 18, ICON_THERMOMETER_16x16, 16, 16, SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(23, 22);
  display.print("TEMP");
  display.setTextSize(2);
  display.setCursor(52, 18);
  display.printf("%.1f", tempC);
  int degX = display.getCursorX() + 3;
  display.drawCircle(degX, 20, 2, SSD1306_WHITE);
  display.setCursor(degX + 5, 18);
  display.print("C");

  // Clean separator (y=38)
  display.drawLine(4, 38, 123, 38, SSD1306_WHITE);

  // Row 2: Droplet icon + HUM + value (y=43..59)
  display.drawBitmap(4, 43, ICON_DROPLET_16x16, 16, 16, SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(23, 47);
  display.print("HUM");
  display.setTextSize(2);
  display.setCursor(52, 43);
  display.printf("%.1f%%", humPct);

  display.display();
}

void setup() {
  Serial.begin(115200);
  delay(400);

  Wire.begin(OLED_SDA, OLED_SCL);
  Wire.setClock(I2C_FREQ_HZ);

  Serial.println();
  Serial.println("====================================================");
  Serial.println("NOVA AI — 08 Environment Display (DHT22 + OLED)");
  Serial.println("====================================================");

  if (!display.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR, true, false)) {
    Serial.println("[ERROR] OLED SSD1306 init failed at 0x3C!");
    oledOk = false;
  } else {
    Wire.setClock(I2C_FREQ_HZ);
    oledOk = true;
    Serial.println("[OK] OLED SSD1306 128x64 ready at 0x3C (100 kHz)");
  }

  dht.begin();
  playStartupAnimation(); // 3-second startup animation (also satisfies DHT22 2s warm-up)
  lastReadMs = 0;
}

void loop() {
  unsigned long now = millis();
  if (sampleCount == 0 || (now - lastReadMs >= READ_INTERVAL_MS)) {
    lastReadMs = now;
    sampleCount++;

    float hum = dht.readHumidity();
    float temp = dht.readTemperature();

    bool valid = !(isnan(hum) || isnan(temp)) &&
                 (temp >= -40.0f && temp <= 80.0f) &&
                 (hum >= 0.0f && hum <= 100.0f);

    if (valid) {
      Serial.printf("[ENV #%lu] t=%lums | STATUS=OK | Temp=%.2f C | Humidity=%.2f %%\n",
                    sampleCount, now, temp, hum);
    } else {
      Serial.printf("[ENV #%lu] t=%lums | STATUS=SENSOR_ERROR | Temp=NaN | Humidity=NaN\n",
                    sampleCount, now);
    }

    // Update OLED only on refresh interval to eliminate flicker
    renderEnvironmentScreen(valid, temp, hum, sampleCount);
  }
}
