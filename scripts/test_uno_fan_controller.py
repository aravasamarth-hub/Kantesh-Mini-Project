"""
NOVA AI — Phase 7 Dry-Contact Relay & Hysteresis Verification Script (Arduino UNO)

Connects to the verified spare Arduino UNO (FTDI VID 0403 / PID 6001, COM5) at 115200 baud.
Tests:
  1. Safe boot state (Commanded=OFF, Contact=OPEN)
  2. Hysteresis over SIMULATED temperatures: [27, 29, 30, 31, 29, 28, 27] C
     - Activate relay (>= 30 C)
     - Release relay (<= 28 C)
     - Maintain previous state between 28 C and 30 C
  3. Real D2 dry-contact feedback verification on every step
  4. 10-second communication timeout safe release
  5. Final state verification: Relay OFF and Contact OPEN
"""

import argparse
import sys
import time
import serial
import serial.tools.list_ports

SIMULATED_TEMPS_C = [27.0, 29.0, 30.0, 31.0, 29.0, 28.0, 27.0]


def find_uno_port(preferred: str = "COM5") -> str:
    ports = list(serial.tools.list_ports.comports())
    for p in ports:
        if p.device.upper() == preferred.upper():
            return p.device
    for p in ports:
        if p.vid == 0x0403 and p.pid == 0x6001:
            return p.device
    raise RuntimeError(f"Verified spare Arduino UNO port ({preferred}) not found. Detected: {[p.device for p in ports]}")


def send_and_wait(ser: serial.Serial, cmd: str, prefix: str, timeout_s: float = 3.0) -> str:
    ser.write((cmd + "\n").encode("ascii"))
    ser.flush()
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        raw = ser.readline()
        if raw:
            line = raw.decode("utf-8", errors="replace").strip()
            if line:
                print(f"  UNO -> {line}")
                if line.startswith(prefix):
                    return line
    raise TimeoutError(f"Timed out waiting for '{prefix}' response to '{cmd}'")


def parse_fields(line: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for part in line.split("|"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            fields[k.strip().split()[-1]] = v.strip()
    return fields


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 7 UNO Dry-Contact Hysteresis Test")
    parser.add_argument("--port", default="COM5", help="Verified spare Arduino UNO COM port")
    args = parser.parse_args()

    port = find_uno_port(args.port)
    print(f"=== NOVA AI Phase 7: UNO Dry-Contact Test on {port} (115200 baud) ===")

    with serial.Serial(port, 115200, timeout=0.5) as ser:
        # Clean DTR reset & drain boot banner
        time.sleep(0.2)
        ser.reset_input_buffer()
        ser.dtr = False
        time.sleep(0.15)
        ser.dtr = True

        boot_ok = False
        deadline = time.time() + 5.0
        while time.time() < deadline:
            raw = ser.readline()
            if raw:
                line = raw.decode("utf-8", errors="replace").strip()
                if line:
                    print(f"  UNO -> {line}")
                if line.startswith("[BOOT]"):
                    f = parse_fields(line)
                    assert f.get("Commanded") == "OFF", f"Expected boot OFF, got {f}"
                    assert f.get("Contact") == "OPEN", f"Expected boot OPEN, got {f}"
                    boot_ok = True
                    break
        assert boot_ok, "Did not receive [BOOT] safe-off confirmation from UNO."

        # 1. Hysteresis sequence on SIMULATED temperatures
        print("\n--- [TEST 1] Hysteresis Sequence (SIMULATED TEMPERATURES) ---")
        fan_state = False  # Starts OFF
        for temp_c in SIMULATED_TEMPS_C:
            if temp_c >= 30.0:
                fan_state = True
                reason = ">= 30C activate"
            elif temp_c <= 28.0:
                fan_state = False
                reason = "<= 28C release"
            else:
                reason = "28-30C hysteresis hold"

            cmd = "FAN_ON" if fan_state else "FAN_OFF"
            expected_cmd = "ON" if fan_state else "OFF"
            expected_contact = "CLOSED" if fan_state else "OPEN"

            print(f"[SIMULATED_TEMP = {temp_c:.1f} C] ({reason}) -> sending {cmd}")
            ack = send_and_wait(ser, cmd, "[ACK]")
            f = parse_fields(ack)
            assert f.get("Commanded") == expected_cmd, f"Mismatch Commanded at {temp_c}C: {f}"
            assert f.get("Contact") == expected_contact, f"Mismatch D2 Contact at {temp_c}C: {f}"

        # 2. Communication timeout & safe release (10s)
        print("\n--- [TEST 2] 10-Second Communication Watchdog Safe Release ---")
        ack_on = send_and_wait(ser, "FAN_ON", "[ACK]")
        f_on = parse_fields(ack_on)
        assert f_on.get("Commanded") == "ON" and f_on.get("Contact") == "CLOSED"

        print("  Waiting 11.5 seconds with NO serial commands to verify automatic safe release...")
        timeout_seen = False
        wait_end = time.time() + 11.5
        while time.time() < wait_end:
            raw = ser.readline()
            if raw:
                line = raw.decode("utf-8", errors="replace").strip()
                if line:
                    print(f"  UNO -> {line}")
                if line.startswith("[WATCHDOG_TIMEOUT]"):
                    f_to = parse_fields(line)
                    assert f_to.get("Commanded") == "OFF", f"Expected OFF on timeout: {f_to}"
                    assert f_to.get("Contact") == "OPEN", f"Expected OPEN on timeout: {f_to}"
                    timeout_seen = True
                    break
        assert timeout_seen, "Did not observe [WATCHDOG_TIMEOUT] safe release within 11.5s!"

        # 3. Final status verification & safe shutdown
        print("\n--- [TEST 3] Final Status & Safe OFF Verification ---")
        st = send_and_wait(ser, "STATUS", "[STATUS]")
        f_st = parse_fields(st)
        assert f_st.get("Commanded") == "OFF" and f_st.get("Contact") == "OPEN", f"Final status failed: {f_st}"

        ack_off = send_and_wait(ser, "FAN_OFF", "[ACK]")
        f_off = parse_fields(ack_off)
        assert f_off.get("Commanded") == "OFF" and f_off.get("Contact") == "OPEN"

    print("\n[PASS] All Phase 7 dry-contact hysteresis & 10s failsafe checks PASSED! Port closed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"\n[FAIL] {exc}", file=sys.stderr)
        raise SystemExit(1)
