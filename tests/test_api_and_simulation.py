"""End-to-end API, Auth, Database, Simulation vs Hardware isolation tests."""

from pathlib import Path
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app


def _make_client(tmp_path: Path, auth_enabled: bool = True) -> TestClient:
    settings = Settings(
        SMARTROOM_MODE="simulation",
        SMARTROOM_AUTH_ENABLED=auth_enabled,
        SMARTROOM_ADMIN_USERNAME="admin",
        SMARTROOM_ADMIN_PASSWORD="test-password",
        SMARTROOM_SECRET_KEY="test-secret-key",
        DATABASE_PATH=str(tmp_path / "test_smartroom.db"),
        HARDWARE_TRANSPORT="http",
        ESP32_BASE_URL="http://127.0.0.1:59999",
        ESP32_TIMEOUT_SECONDS=0.2,
    )
    app = create_app(settings)
    return TestClient(app)


def test_auth_protects_hardware_and_device_endpoints(tmp_path: Path):
    with _make_client(tmp_path, auth_enabled=True) as client:
        # Public read allowed
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["mode"] == "simulation"

        # Device control blocked without auth
        unauth = client.post("/api/devices/fan", json={"state": True})
        assert unauth.status_code == 401

        # Login (case-insensitive username) and control
        login = client.post(
            "/api/auth/login",
            json={"username": "Admin", "password": "test-password"},
        )
        assert login.status_code == 200
        token = login.json()["access_token"]

        ok = client.post(
            "/api/devices/fan",
            json={"state": True},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert ok.status_code == 200
        assert ok.json()["fan_on"] is True
        assert ok.json()["auto_mode"] is False


def test_hardware_mode_never_falls_back_to_simulation(tmp_path: Path):
    with _make_client(tmp_path, auth_enabled=False) as client:
        sw = client.post("/api/mode", json={"mode": "hardware"})
        assert sw.status_code == 200
        data = sw.json()
        assert data["mode"] == "hardware"
        assert data["is_simulated"] is False
        assert data["temperature_c"] is None

        # Attempting to control disconnected ESP32 returns 503 instead of faking success
        ctrl = client.post("/api/devices/light", json={"state": True})
        assert ctrl.status_code == 503

        # Simulation triggers are rejected in hardware mode
        sim_trig = client.post("/api/simulation/trigger", json={"event": "gas_spike"})
        assert sim_trig.status_code == 400


def test_voice_endpoint_and_simulation_history(tmp_path: Path):
    with _make_client(tmp_path, auth_enabled=False) as client:
        trig = client.post("/api/simulation/trigger", json={"event": "gas_spike"})
        assert trig.status_code == 200
        assert trig.json()["state"]["gas_relative_pct"] > 45.0

        voice = client.post("/api/voice/command", json={"text": "Hey Nova, turn off the fan"})
        assert voice.status_code == 200
        assert voice.json()["intent"] == "fan_off"
        assert voice.json()["state"]["fan_on"] is False

        hist = client.get("/api/voice/history")
        assert hist.status_code == 200
        assert len(hist.json()["items"]) == 1
