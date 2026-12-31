"""Tests for sensor validation and scientific integrity rules."""

from backend.services.sensor_validator import validate_sensor_payload


def test_valid_sensor_payload_computes_relative_gas_without_fabricating_aqi():
    payload = {
        "temperature_c": 28.456,
        "humidity_pct": 58.2,
        "gas_raw": 1024,
        "motion_detected": True,
        "sound_detected": False,
    }
    res = validate_sensor_payload(payload)
    assert res["temperature_c"] == 28.46
    assert res["humidity_pct"] == 58.2
    assert res["gas_raw"] == 1024
    assert res["gas_relative_pct"] == 25.0
    assert res["pm25_ugm3"] is None
    assert res["co2_ppm"] is None
    assert "aqi" not in res
    assert res["sensor_health"]["dht_temperature"]["ok"] is True
    assert res["sensor_health"]["mq_gas"]["ok"] is True


def test_invalid_or_nan_sensors_marked_faulted():
    payload = {
        "temperature_c": float("nan"),
        "humidity_pct": 140.0,
        "gas_raw": 9999,
    }
    res = validate_sensor_payload(payload)
    assert res["temperature_c"] is None
    assert res["humidity_pct"] is None
    assert res["gas_raw"] is None
    assert res["gas_relative_pct"] is None
    assert res["sensor_health"]["dht_temperature"]["ok"] is False
    assert res["sensor_health"]["dht_humidity"]["ok"] is False
    assert res["sensor_health"]["mq_gas"]["ok"] is False
