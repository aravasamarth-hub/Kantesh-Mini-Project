lkoolplop;[89# ESP32-WROOM-32 Driver Installation & Hardware Diagnostic Report

**Project:** `D:\kantesh mini project\SmartRoom-AI`  
**Board Verified Physically:** ESP32 DevKit V1 (30-pin), `CP2102` (U2 USB-to-UART), `1117C 3.3V` regulator, Micro-USB connector  
**Safety Status:** `ACTUATORS_VERIFIED = false` in `firmware/main/smartroom_esp32/config.h` (no actuators enabled, external components disconnected)

---

## 1. Driver Installation Status (Current)
- **Existing Windows Driver Store (`pnputil /enum-drivers`):**
  - `ch341ser.inf` (`wch.cn`, v3.9.2024.9) — Installed (`oem29.inf`)
  - `ftdibus.inf` / `ftdiport.inf` (`FTDI`, v2.12.36.20) — Installed (`oem234.inf` / `oem235.inf`)
  - `silabser.inf` (`Silicon Laboratories Inc.`, `12/10/2025 11.5.0.417`, Universal) — Installed (`oem236.inf`)
  - `silabser.inf` (`Silicon Laboratories Inc.`, **`08/14/2026 11.6.0.420`**, Universal) — **INSTALLED LATEST** (`oem240.inf`, ExitCode `0`, no Windows restart required)
- **User-Provided Driver Package (`11.6.0.420`):**
  - Location: `D:\kantesh mini project\CP210x_Universal_Windows_Driver\`
  - Files Verified: `silabser.inf`, `silabser.cat`, `x64\silabser.sys` (158,440 bytes)

## 2. Driver Version & Digital Signature Verification
- **Latest INF Version (`D:\kantesh mini project\CP210x_Universal_Windows_Driver\silabser.inf`):** `DriverVer = 08/14/2026, 11.6.0.420` (`Provider = "Silicon Laboratories Inc."`)
- **Supported Hardware IDs in INF:** Includes `USB\VID_10C4&PID_EA60` ("Silicon Labs CP210x USB to UART Bridge")
- **Authenticode Signatures (`Get-AuthenticodeSignature` on `11.6.0.420`):**
  - `silabser.cat`: `Valid` — Signed by `Microsoft Windows Hardware Compatibility Publisher` (WHQL)
  - `x64\silabser.sys`: `Valid` — Signed by `Silicon Laboratories Inc.` (DigiCert Trusted G4 Code Signing RSA4096 SHA384 2021 CA1, valid until `10-11-2027`)

## 3. Baseline USB Detection Results (ESP32 Disconnected)
Captured via `Win32_PnPEntity` before driver install and before reconnecting the ESP32:
- `USB\VID_0489&PID_E123\00E04C000001` — Realtek Bluetooth Adapter (`OK`)
- `USB\VID_3277&PID_0093` (and `MI_00` / `MI_02`) — ASUS FHD webcam / Camera DFU Device (`OK`)
- `USB\ROOT_HUB30` (x2) — USB Root Hub (USB 3.0) (`OK`)

## 4. Post-Reconnect USB Detection, Hardware IDs & COM Port Status
Executed immediately after `oem236.inf` (`silabser.inf` v11.5.0.417) installation and physical ESP32 reconnection:
- **USB & Ports PnP Comparison (`Win32_PnPEntity`):** **100% identical to pre-reconnect baseline.** Zero new USB devices and zero errored devices (`ConfigManagerErrorCode != 0`) appeared.
- **Silicon Labs `VID_10C4` Check (`Get-PnpDevice` present + historical):** **0 matches.** `VID_10C4` has never enumerated on this Windows 11 system.
- **Registry `SERIALCOMM` & `Win32_SerialPort`:** **Empty** (0 ports).
- **Python `pyserial` (`list_ports.comports()`):** `Count: 0`.
- **Arduino CLI (`arduino-cli board list`):** `No boards found.`
- **Windows Event Log (last 15 min):** **0 USB / Kernel-PnP device attachment events.**
- **Laptop USB Host Controllers (`Get-PnpDevice -Class USB`):** Intel USB 3.20 & USB 3.10 eXtensible Host Controllers and both USB Root Hubs report `Status: OK, Present: True`.

### Current Verified Detection (`COM4` — USB Data Link Working!)
- **Device Manager / `Win32_PnPEntity`:** `Silicon Labs CP210x USB to UART Bridge (COM4)` — `Status: OK`, `PNPClass: Ports`, `ConfigManagerErrorCode: 0`
- **Hardware ID (`PNPDeviceID`):** `USB\VID_10C4&PID_EA60\0001` (`VID=10C4`, `PID=EA60`, `SER=0001`, `LOCATION=1-2`)
- **Registry `SERIALCOMM`:** `\Device\Silabser0 : COM4`
- **Python `pyserial` (`list_ports.comports()`):** `Count: 1` (`COM4 | desc=Silicon Labs CP210x USB to UART Bridge (COM4) | mfg=Silicon Labs | vid=4292 | pid=60000 | hwid=USB VID:PID=10C4:EA60 SER=0001 LOCATION=1-2`)
- **Arduino CLI (`arduino-cli board list`):** `COM4 serial Serial Port (USB)` (`Unknown` is normal for generic CP2102 USB-UART bridges; target FQBN is `esp32:esp32:esp32`)

## 5. Firmware Compilation, Upload & Live Serial Heartbeat Results
- **Sketch Uploaded:** `firmware/component_tests/01_serial_heartbeat/01_serial_heartbeat.ino` ONLY (`ACTUATORS_VERIFIED` remains `false`; main SmartRoom firmware not uploaded).
- **Compilation:** **PASSED** (`esp32:esp32:esp32`, 289,565 bytes flash / 22%, 23,216 bytes RAM / 7%).
- **Upload (`esptool v5.3.1` on `COM4`):** **PASSED** (0 errors, auto-reset worked without pressing `BOOT`).
  - Detected Chip: `ESP32-D0WD-V3 (revision v3.1)`, `40MHz` crystal, MAC `70:4b:ca:48:67:80`, `4MB` Flash (`4194304 bytes`).
- **Actual Serial Monitor Output (`COM4` @ `115200` baud, port closed cleanly afterward):**
  ```text
  ==========================================
  NOVA AI — Component Test 01: Serial Check
  ==========================================
  Chip Model   : ESP32-D0WD-V3
  Chip Revision: 301
  CPU Freq MHz : 240
  Flash Size   : 4194304 bytes
  Status       : SAFE IDLE (No external loads active)
  ------------------------------------------
  [HEARTBEAT #1] uptime_ms=2000 | free_heap=336716 bytes
  [HEARTBEAT #2] uptime_ms=4000 | free_heap=336716 bytes
  [HEARTBEAT #3] uptime_ms=6000 | free_heap=336716 bytes
  [HEARTBEAT #4] uptime_ms=8000 | free_heap=336716 bytes
  ```
- **Serial Port Status After Test:** `PORT_CLOSED: True` (`24` lines captured without framing/communication errors).

## 6. Confirmed vs. Suspected Issues
- **Resolved:**
  1. Silicon Labs CP210x Universal Windows Driver (`silabser.inf` **v11.6.0.420**, `oem240.inf`) is installed cleanly alongside `ch341ser.inf` and `ftdiport.inf`.
  2. USB data communication is now **CONFIRMED WORKING** on **`COM4`** (`Silicon Labs CP210x USB to UART Bridge`, `USB\VID_10C4&PID_EA60\0001`, `ConfigManagerErrorCode: 0`).
- **Confirmed Earlier (Historical):**
  1. The previous cable/port combination had no working USB `D+`/`D-` data connection (neither ESP32 nor ESP8266 enumerated on it).

## 7. Hardware Safety Observations
- You reported the board previously felt **comfortably warm** (no burning smell or burnt marks observed). Keep watching temperature: if the board becomes unusually/painfully hot at any point, unplug it immediately and stop testing.
- Keep all external wires, breadboard, sensors, and relays disconnected during the heartbeat test.

## 8. Recommended Next Steps
1. **Unplug USB** before connecting any wires.
2. **Next Physical Component (Component Test 02):** One LED + one 220Ω–330Ω current-limiting resistor on provisional `GPIO23` (`D23`) and `GND` (wait for user confirmation before wiring/uploading `02_led_blink_test.ino`).
3. Share close-up photos of your ESP32 pin labels, MQ gas modules, 4-pin OLED, relay modules, and 12V adapter sticker before Day 2 multi-sensor wiring.
