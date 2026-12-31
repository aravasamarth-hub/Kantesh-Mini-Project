/*
 * NOVA AI — SmartRoom AI
 * Component Test 07c: SSD1306 128x64 OLED Display Test (100 kHz I2C)
 *
 * Physical Wiring:
 *   GND -> ESP32 GND
 *   VCC -> ESP32 3.3V
 *   SCL -> ESP32 GPIO22
 *   SDA -> ESP32 GPIO21
 *
 * Displays: "NOVA AI", "SYSTEM ONLINE", and a smooth loading animation.
 * Safety: Does NOT activate any other GPIO components.
 */

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
#define OLED_RESET -1
#define OLED_SDA 21
#define OLED_SCL 22

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);
uint8_t detectedAddr = 0;
bool oledInitialized = false;
int progressPct = 0;
const char spinnerChars[4] = {'|', '/', '-', '\\'};
int spinIdx = 0;

uint8_t detectOledAddress() {
  const uint8_t candidates[2] = {0x3C, 0x3D};
  for (int i = 0; i < 2; i++) {
    Wire.beginTransmission(candidates[i]);
    if (Wire.endTransmission() == 0) {
      return candidates[i];
    }
  }
  for (uint8_t addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      return addr;
    }
  }
  return 0;
}

void drawFrame(int pct, char spin) {
  display.clearDisplay();

  // Outer frame
  display.drawRoundRect(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, 6, SSD1306_WHITE);

  // Header
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(2);
  display.setCursor(22, 10);
  display.print("NOVA AI");

  // Status line
  display.setTextSize(1);
  display.setCursor(24, 32);
  display.print("SYSTEM ONLINE");

  // Loading bar
  int barX = 14;
  int barY = 46;
  int barW = 86;
  int barH = 10;
  display.drawRoundRect(barX, barY, barW, barH, 3, SSD1306_WHITE);
  int fillW = ((barW - 4) * pct) / 100;
  if (fillW > 0) {
    display.fillRect(barX + 2, barY + 2, fillW, barH - 4, SSD1306_WHITE);
  }

  // Spinner + percentage
  display.setCursor(105, 47);
  display.printf("%c", spin);

  display.display();
}

void setup() {
  Serial.begin(115200);
  delay(400);

  Wire.begin(OLED_SDA, OLED_SCL);
  Wire.setClock(100000); // 100 kHz

  Serial.println();
  Serial.println("================================================");
  Serial.println("NOVA AI — Component Test 07c: SSD1306 128x64");
  Serial.println("================================================");

  detectedAddr = detectOledAddress();
  if (detectedAddr == 0) {
    Serial.println("[ERROR] No I2C OLED found on SDA=21, SCL=22 at 100 kHz!");
    return;
  }
  Serial.printf("[FOUND] OLED I2C address: 0x%02X\n", detectedAddr);

  // Keep 100 kHz during and after Adafruit_SSD1306::begin
  if (!display.begin(SSD1306_SWITCHCAPVCC, detectedAddr, true, false)) {
    Serial.println("[ERROR] SSD1306 allocation/init failed!");
    return;
  }
  Wire.setClock(100000);
  oledInitialized = true;

  Serial.printf("[OK] SSD1306 initialized at 0x%02X (128x64, 100 kHz)\n", detectedAddr);
  Serial.println("[DISPLAY] Rendering: NOVA AI | SYSTEM ONLINE | Loading animation");
  drawFrame(0, spinnerChars[0]);
}

void loop() {
  if (!oledInitialized) {
    delay(2000);
    return;
  }

  progressPct = (progressPct + 5) % 105;
  spinIdx = (spinIdx + 1) % 4;
  drawFrame(progressPct, spinnerChars[spinIdx]);

  if (progressPct == 0 || progressPct == 50 || progressPct == 100) {
    Serial.printf("[OLED_LOOP] addr=0x%02X | progress=%d%% | status=ANIMATING\n",
                  detectedAddr, progressPct);
  }
  delay(120);
}
