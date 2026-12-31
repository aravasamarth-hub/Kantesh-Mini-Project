# JARVIS AI — Supported Voice & Text Commands

All SmartRoom hardware and laptop actions are routed exclusively through JARVIS AI's **deterministic allowlisted command parser** (`voice_assistant/command_parser.py`). General AI conversation models never execute hardware or shell commands directly.

---

## 1. Wake Word & 10-Minute (600-Second) Session Control
| Phrase | Behavior |
|---|---|
| `"Hey Jarvis"` / `"Jarvis"` / `"Hello Jarvis"` / `"Activate Jarvis"` | Activates a **600-second (10-minute)** active session and replies: `"Yes Sir, I am listening."` Consecutive commands work without repeating the wake word. |
| `"Stay active"` / `"Stay awake"` / `"Extend session"` | Resets the active listening countdown back to `600` seconds. |
| `"Go to sleep"` / `"Enter standby"` | Immediately closes the active session and replies: `"Sir, I am entering standby mode."` |
| `"Stop speaking"` / `"Be quiet"` / `"Silence"` | Immediately cancels active TTS audio output. |

---

## 2. SmartRoom Lighting (`ESP32 COM4 • GPIO23`)
| Command | Action |
|---|---|
| `"Turn on the light"` / `"Switch on the light"` / `"Light on"` | Turns `GPIO23` LED ON and enters manual priority override (`light_auto=false`). |
| `"Turn off the light"` / `"Switch off the light"` / `"Light off"` | Turns `GPIO23` LED OFF and enters manual priority override. |
| `"Enable automatic lighting"` / `"Enable automatic room mode"` | Restores PIR motion lighting with 30-second continuous-LOW auto-off (`LIGHT_AUTO`). |
| `"Disable automatic lighting"` | Switches to manual priority control. |
| `"Turn on the light for five minutes"` | Turns LED ON now and schedules non-blocking automatic OFF after `300s`. |
| `"Is the light on?"` | Reports current `GPIO23` light state (`ON`/`OFF`) and `AUTO`/`MANUAL` mode. |

---

## 3. Fan Relay Controller (`Arduino UNO COM3 • D7 Active-LOW`, No `D2` Feedback)
> Safety Note: Fan control respects `actuator_locked=true` and UNO connectivity. Commanded relay state is reported honestly without claiming physical blade rotation verification.

| Command | Action |
|---|---|
| `"Turn on the fan"` / `"Start the fan"` / `"Fan on"` | Commands UNO `D7` ON (if UNO connected and safety lock unlocked). |
| `"Turn off the fan"` / `"Stop the fan"` / `"Fan off"` | Commands UNO `D7` OFF safely. |
| `"Enable automatic fan"` | Restores `30.0°C ON / 28.0°C OFF` temperature hysteresis. |
| `"Disable automatic fan"` | Disables automatic temperature fan mode for manual priority. |
| `"Turn on the fan for five minutes"` | Commands fan ON and schedules non-blocking OFF after `300s` (when unlocked/simulation). |
| `"Turn off the fan after ten minutes"` | Schedules non-blocking fan OFF after `600s`. |
| `"Is the fan running?"` | Reports UNO connectivity, safety lock state, and commanded `D7` state (`No D2 feedback`). |

---

## 4. Combined Commands & Sensor Telemetry
| Command | Action |
|---|---|
| `"Turn on both light and fan"` | Turns room light ON and commands fan ON (reporting safety lock / UNO status honestly if locked or offline). |
| `"Turn off both light and fan"` / `"Turn off everything"` | Turns light OFF and commands fan OFF. |
| `"What is the room temperature?"` | Reads live `DHT22` (`GPIO4`) temperature in °C. |
| `"What is the humidity?"` | Reads live `DHT22` (`GPIO4`) relative humidity in %. |
| `"How is the air quality?"` | Reports uncalibrated `MQ-135` (`GPIO32`) raw ADC (`0–4095`), millivolts, and diagnostic trend without inventing AQI/CO₂/ppm. |
| `"Is anyone in the room?"` | Reports live `HC-SR501 PIR` (`GPIO27`) motion state (or warmup remaining seconds). |
| `"Give me the complete room status"` | Reports live temperature, humidity, uncalibrated MQ-135, PIR motion, light state, and relay status. |

---

## 5. Multilingual & Local Laptop Commands
- **Hindi:** `"नमस्ते जार्विस"`, `"पंखा चालू करो"`, `"कमरे का तापमान क्या है?"`, `"लाइट बंद करो"`
- **Kannada:** `"ನಮಸ್ಕಾರ ಜಾರ್ವಿಸ್"`, `"ಯಾರಾದರೂ ರೂಮಿನಲ್ಲಿ ಇದ್ದಾರಾ?"`, `"ಲೈಟ್ ಆನ್ ಮಾಡು"`
- **Dashboard & Reports:** `"Open dashboard"`, `"Show today's sensor history"`, `"Export today's report"`
- **Allowlisted Localhost Laptop Control:** `"What time is it?"`, `"Open Calculator"`, `"Open Notepad"`, `"Open Chrome"`, `"Search Google for ..."`, `"Play music"` (blocked with HTTP `403` for remote LAN phones).
