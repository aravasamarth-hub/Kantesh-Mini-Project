"""Tests for AutomationEngine hysteresis, motion timeout, clap toggle, and sensor fault safety."""

from backend.automation.engine import AutomationEngine
from backend.database.db import DEFAULT_RULES


def test_gas_hysteresis_prevents_relay_chatter():
    engine = AutomationEngine()
    rules = dict(DEFAULT_RULES, gas_threshold_pct=50.0, gas_hysteresis_pct=10.0, temp_fan_enabled=False)

    # Below threshold -> fan stays OFF
    s1 = {"auto_mode": True, "gas_relative_pct": 45.0, "temperature_c": 25.0, "sensor_health": {}}
    d1 = engine.evaluate(s1, rules, now_ts=100.0)
    assert d1["fan_on"] is False
    assert d1["buzzer_on"] is False

    # Cross threshold -> fan + buzzer ON, alert raised
    s2 = {"auto_mode": True, "gas_relative_pct": 52.0, "temperature_c": 25.0, "sensor_health": {}}
    d2 = engine.evaluate(s2, rules, now_ts=102.0)
    assert d2["fan_on"] is True
    assert d2["buzzer_on"] is True
    assert any(code == "GAS_ELEVATED" for _, code, _ in d2["alerts"])

    # Drop to 44% (still inside 40..50 hysteresis band) -> fan stays ON!
    s3 = {"auto_mode": True, "gas_relative_pct": 44.0, "temperature_c": 25.0, "sensor_health": {}}
    d3 = engine.evaluate(s3, rules, now_ts=104.0)
    assert d3["fan_on"] is True

    # Drop below 40% (50 - 10) -> fan turns OFF
    s4 = {"auto_mode": True, "gas_relative_pct": 39.0, "temperature_c": 25.0, "sensor_health": {}}
    d4 = engine.evaluate(s4, rules, now_ts=106.0)
    assert d4["fan_on"] is False


def test_motion_light_and_timeout():
    engine = AutomationEngine()
    rules = dict(DEFAULT_RULES, light_timeout_seconds=30)

    d1 = engine.evaluate({"auto_mode": True, "motion_detected": True, "light_on": False}, rules, now_ts=1000.0)
    assert d1["light_on"] is True

    d2 = engine.evaluate({"auto_mode": True, "motion_detected": False, "light_on": True}, rules, now_ts=1015.0)
    assert d2["light_on"] is True

    d3 = engine.evaluate({"auto_mode": True, "motion_detected": False, "light_on": True}, rules, now_ts=1031.0)
    assert d3["light_on"] is False


def test_manual_mode_does_not_override_actuators():
    engine = AutomationEngine()
    rules = dict(DEFAULT_RULES)
    d = engine.evaluate(
        {
            "auto_mode": False,
            "gas_relative_pct": 85.0,
            "sensor_health": {"dht_temperature": {"ok": False, "reason": "NaN"}},
        },
        rules,
        now_ts=10.0,
    )
    assert d["fan_on"] is None
    assert d["light_on"] is None
    assert any(code.startswith("SENSOR_FAULT") for _, code, _ in d["alerts"])
