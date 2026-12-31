"""Sensor reading validation and scientific-integrity checks."""

import math
from typing import Any


def _is_valid_number(val: Any) -> bool:
    if val is None or isinstance(val, bool):
        return False
    try:
        f = float(val)
        return not (math.isnan(f) or math.isinf(f))
    except (TypeError, ValueError):
        return False


def validate_sensor_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """
    Validate raw sensor values and build explicit per-sensor health status.
    Never fabricates AQI, PM2.5, CO2, or calibrated ppm from MQ raw readings.
    """
    health: dict[str, dict[str, Any]] = {}
    cleaned = dict(payload)

    # Temperature (DHT11: 0..50C typical, DHT22: -40..80C)
    temp = payload.get("temperature_c")
    if not _is_valid_number(temp) or not (-20.0 <= float(temp) <= 80.0):
        cleaned["temperature_c"] = None
        health["dht_temperature"] = {
            "ok": False,
            "reason": "Missing or out-of-range temperature reading",
        }
    else:
        cleaned["temperature_c"] = round(float(temp), 2)
        health["dht_temperature"] = {"ok": True, "reason": "Valid"}

    # Humidity (0..100%)
    hum = payload.get("humidity_pct")
    if not _is_valid_number(hum) or not (0.0 <= float(hum) <= 100.0):
        cleaned["humidity_pct"] = None
        health["dht_humidity"] = {
            "ok": False,
            "reason": "Missing or out-of-range humidity reading",
        }
    else:
        cleaned["humidity_pct"] = round(float(hum), 2)
        health["dht_humidity"] = {"ok": True, "reason": "Valid"}

    # MQ Gas Analog (12-bit ESP32 ADC: 0..4095)
    gas_raw = payload.get("gas_raw")
    if not _is_valid_number(gas_raw) or not (0 <= int(gas_raw) <= 4095):
        cleaned["gas_raw"] = None
        cleaned["gas_relative_pct"] = None
        health["mq_gas"] = {
            "ok": False,
            "reason": "Missing or out-of-range ADC reading (expected 0-4095)",
        }
    else:
        raw_int = int(gas_raw)
        cleaned["gas_raw"] = raw_int
        cleaned["gas_relative_pct"] = round((raw_int / 4095.0) * 100.0, 1)
        health["mq_gas"] = {
            "ok": True,
            "reason": "Relative uncalibrated ADC reading only (not calibrated ppm/AQI)",
        }

    # Optional MQ-2 Combustible Gas / Smoke Analog (GPIO34/35/33 — never fake calibrated ppm)
    if "mq2_raw" in payload and payload.get("mq2_raw") is not None:
        mq2_val = payload.get("mq2_raw")
        if not _is_valid_number(mq2_val) or not (0 <= int(mq2_val) <= 4095):
            cleaned["mq2_raw"] = None
            cleaned["mq2_relative_pct"] = None
            health["mq2_gas"] = {
                "ok": False,
                "reason": "Invalid MQ-2 ADC reading (expected 0-4095)",
            }
        else:
            mq2_int = int(mq2_val)
            cleaned["mq2_raw"] = mq2_int
            cleaned["mq2_relative_pct"] = round((mq2_int / 4095.0) * 100.0, 1)
            health["mq2_gas"] = {
                "ok": True,
                "reason": "Relative uncalibrated MQ-2 ADC reading only (not calibrated ppm)",
            }
    else:
        cleaned["mq2_raw"] = None
        cleaned["mq2_relative_pct"] = None

    # Optional future dedicated sensors (only populated if explicitly present & valid)
    cleaned["pm25_ugm3"] = (
        round(float(payload["pm25_ugm3"]), 1)
        if _is_valid_number(payload.get("pm25_ugm3"))
        and 0.0 <= float(payload["pm25_ugm3"]) <= 1000.0
        else None
    )
    cleaned["co2_ppm"] = (
        int(payload["co2_ppm"])
        if _is_valid_number(payload.get("co2_ppm"))
        and 250 <= int(payload["co2_ppm"]) <= 10000
        else None
    )

    cleaned["motion_detected"] = bool(payload.get("motion_detected", False))
    cleaned["sound_detected"] = bool(payload.get("sound_detected", False))
    cleaned["location_id"] = str(payload.get("location_id") or "room_1")
    cleaned["sensor_health"] = health
    return cleaned
