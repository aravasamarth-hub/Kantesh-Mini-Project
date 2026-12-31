"""Tests for SQLite persistence, alert acknowledgement, frontend serving, and WebSocket."""

from pathlib import Path
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.database.db import Database
from backend.main import create_app


def test_sqlite_history_rules_and_alerts(tmp_path: Path):
    db = Database(tmp_path / "db_unit.sqlite")
    row_id = db.insert_reading(
        {
            "mode": "simulation",
            "temperature_c": 26.5,
            "humidity_pct": 52.0,
            "gas_raw": 700,
            "gas_relative_pct": 17.1,
            "motion_detected": True,
            "fan_on": False,
            "light_on": True,
        }
    )
    assert row_id >= 1
    hist = db.get_history(limit=10)
    assert len(hist) == 1
    assert hist[0]["temperature_c"] == 26.5
    assert hist[0]["light_on"] is True

    updated = db.update_rules({"temp_threshold_c": 28.5, "light_timeout_seconds": 60})
    assert updated["temp_threshold_c"] == 28.5
    assert updated["light_timeout_seconds"] == 60

    alert_id = db.create_alert("warning", "TEST_CODE", "Test alert message")
    assert alert_id is not None
    # Duplicate unacked alert with same code is suppressed
    assert db.create_alert("warning", "TEST_CODE", "Duplicate") is None
    assert db.acknowledge_alert(alert_id) is True
    assert db.acknowledge_alert(alert_id) is False


def test_frontend_routes_and_websocket(tmp_path: Path):
    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=False,
        DATABASE_PATH=str(tmp_path / "fe_test.db"),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/css/styles.css").status_code == 200
        assert client.get("/js/app.js").status_code == 200
        assert client.get("/manifest.webmanifest").status_code == 200
        assert client.get("/sw.js").status_code == 200

        with client.websocket_connect("/ws/live") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "state"
            assert msg["data"]["mode"] == "simulation"
            assert msg["data"]["is_simulated"] is True
