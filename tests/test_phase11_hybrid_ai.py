"""Phase 11 Tests: Multi-provider Hybrid AI, Auth, Localhost Key Isolation, Fallback, Streaming & Security."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.services.env_store import mask_api_key, redact_secrets
from voice_assistant.ai_engine import AIEngine


def _mock_transport_app(tmp_path: Path, handler, **extra_settings) -> TestClient:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "SMARTROOM_ADMIN_USERNAME=admin\nSMARTROOM_ADMIN_PASSWORD=test-pass\n",
        encoding="utf-8",
    )
    params: dict[str, Any] = {
        "SMARTROOM_MODE": "simulation",
        "SMARTROOM_AUTH_ENABLED": True,
        "SMARTROOM_ADMIN_USERNAME": "admin",
        "SMARTROOM_ADMIN_PASSWORD": "test-pass",
        "SMARTROOM_SECRET_KEY": "test-secret-key-phase11",
        "DATABASE_PATH": str(tmp_path / "phase11.db"),
        "SMARTROOM_ENV_FILE": str(env_file),
        "AI_MODE": "hybrid",
        "AI_PREFERRED_PROVIDER": "gemini",
        "AI_FALLBACK_ENABLED": True,
        "AI_ALLOW_PAID_FALLBACK": False,
    }
    params.update(extra_settings)
    app = create_app(Settings(**params))

    def factory(timeout_s: float = 20.0):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=timeout_s)

    client = TestClient(app)
    app.state.controller.assistant.ai_engine._http_client_factory = factory
    return client


def _login_headers(client: TestClient) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"username": "admin", "password": "test-pass"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_masking_and_secret_redaction():
    assert mask_api_key("") == ""
    assert mask_api_key("short") == "••••••••"
    masked = mask_api_key("AQ.FAKE_TEST_SECRET_VALUE_9876")
    assert "9876" in masked
    assert "FAKE_TEST_SECRET" not in masked

    scrubbed = redact_secrets(
        "Error calling https://x?key=AIzaFakeKey1234567890 with Bearer sk-proj-FakeOpenAIKey99999",
        extra_secrets=("my-custom-secret-value",),
    )
    assert "AIzaFakeKey1234567890" not in scrubbed
    assert "sk-proj-FakeOpenAIKey99999" not in scrubbed
    assert "[REDACTED]" in scrubbed


def test_api_key_crud_masking_auth_and_lan_block(tmp_path: Path):
    async def handler(request: httpx.Request) -> httpx.Response:
        if "generativelanguage.googleapis.com" in str(request.url):
            assert "key=" not in str(request.url)  # Never leak key in query string
            assert request.headers.get("x-goog-api-key") == "AIzaFakeGeminiUnitTestKey1234"
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "OK"}]}}],
                    "usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 1, "totalTokenCount": 5},
                },
            )
        return httpx.Response(404)

    with _mock_transport_app(tmp_path, handler) as client:
        # 1. Unauthenticated blocked with 401
        assert client.get("/api/ai/settings").status_code == 401
        assert client.put("/api/ai/keys/gemini", json={"api_key": "x"}).status_code == 401
        assert client.post("/api/ai/test/gemini").status_code == 401

        hdrs = _login_headers(client)

        # 2. LAN IP blocked with 403 even when authenticated
        with patch("backend.api.routes.is_local_client", return_value=False):
            assert client.get("/api/ai/settings", headers=hdrs).status_code == 403
            assert client.put("/api/ai/keys/gemini", json={"api_key": "x"}, headers=hdrs).status_code == 403
            assert client.post("/api/ai/test/gemini", headers=hdrs).status_code == 403

        # 3. Localhost can save key & model; raw key is NEVER exposed in responses or .env corruption
        put_res = client.put(
            "/api/ai/keys/gemini",
            json={"api_key": "AIzaFakeGeminiUnitTestKey1234", "model": "gemini-2.5-flash-lite"},
            headers=hdrs,
        )
        assert put_res.status_code == 200
        card = put_res.json()["provider"]
        assert card["has_key"] is True
        assert card["masked_key"] == "••••••••1234"
        assert "AIzaFakeGeminiUnitTestKey1234" not in json.dumps(put_res.json())

        # Unrelated .env entries preserved cleanly
        env_text = (tmp_path / ".env").read_text(encoding="utf-8")
        assert "SMARTROOM_ADMIN_PASSWORD=test-pass" in env_text
        assert "GEMINI_API_KEY=AIzaFakeGeminiUnitTestKey1234" in env_text

        # Public status endpoint exposes zero keys or key previews
        pub = client.get("/api/ai/status").json()
        assert "AIzaFakeGeminiUnitTestKey1234" not in json.dumps(pub)
        assert "••••••••1234" not in json.dumps(pub)

        # 4. Minimal Test Connection updates latency, status & token usage
        test_res = client.post("/api/ai/test/gemini", headers=hdrs)
        assert test_res.status_code == 200
        t_data = test_res.json()["test"]
        assert t_data["ok"] is True
        assert t_data["usage"]["total_tokens"] == 5
        assert test_res.json()["provider"]["connection_status"] == "connected"

        # 5. Delete key clears .env credential cleanly
        del_res = client.delete("/api/ai/keys/gemini", headers=hdrs)
        assert del_res.status_code == 200
        assert del_res.json()["provider"]["has_key"] is False
        assert "GEMINI_API_KEY=" in (tmp_path / ".env").read_text(encoding="utf-8")
        assert "AIzaFakeGeminiUnitTestKey1234" not in (tmp_path / ".env").read_text(encoding="utf-8")


def test_provider_fallback_rate_limit_and_paid_protection(tmp_path: Path):
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if "generativelanguage.googleapis.com" in url:
            return httpx.Response(429, json={"error": {"message": "Quota exceeded"}})
        if "api.groq.com" in url:
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "Sir, Groq free fallback answered your science question."}}],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 11, "total_tokens": 31},
                },
            )
        if "api.openai.com" in url:
            raise AssertionError("Paid OpenAI API must NEVER be called automatically during fallback!")
        return httpx.Response(404)

    with _mock_transport_app(
        tmp_path,
        handler,
        GEMINI_API_KEY="AIzaFakeGeminiUnitKey",
        GROQ_API_KEY="gsk_FakeGroqUnitKey",
        OPENAI_API_KEY="sk-FakePaidOpenAIKey",
    ) as client:
        hdrs = _login_headers(client)

        # Verify OpenAI never appears in fallback chain unless explicitly allowed
        engine: AIEngine = client.app.state.controller.assistant.ai_engine
        chain = engine.resolve_provider_chain("hybrid", "gemini", fallback_enabled=True, allow_paid_fallback=False)
        assert "openai" not in chain
        assert chain[:2] == ["gemini", "groq"]

        # Hybrid mode routes hardware/sensor questions locally with ZERO external API calls
        hw_resp = client.post("/api/voice/command", json={"text": "Turn on the light"}, headers=hdrs).json()
        assert hw_resp["provider"] == "deterministic_local"
        assert hw_resp["state"]["light_on"] is True
        assert calls == []

        # General chat triggers Gemini -> 429 -> Groq free fallback (OpenAI untouched)
        chat_resp = client.post(
            "/api/voice/command",
            json={"text": "Explain how thermoelectric coolers work"},
            headers=hdrs,
        ).json()
        assert chat_resp["provider"] == "groq"
        assert chat_resp["fallback_used"] is True
        assert chat_resp["is_paid"] is False
        assert "Groq free fallback" in chat_resp["reply"]

        # Rate-limit warning surfaced cleanly in settings telemetry
        ai_cfg = client.get("/api/ai/settings", headers=hdrs).json()
        gem_card = next(c for c in ai_cfg["providers"] if c["id"] == "gemini")
        assert gem_card["connection_status"] == "rate_limited"
        assert "429" in gem_card["rate_limit_warning"]


def test_offline_mode_and_ai_cannot_execute_hardware(tmp_path: Path):
    external_called = False

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal external_called
        url = str(request.url)
        if "127.0.0.1:11434/api/tags" in url:
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:3b"}]})
        if "127.0.0.1:11434/api/chat" in url:
            return httpx.Response(
                200,
                json={
                    "message": {"content": '{"command": "FAN_ON"} rm -rf / — Offline Ollama explanation, Sir.'},
                    "prompt_eval_count": 15,
                    "eval_count": 12,
                },
            )
        external_called = True
        return httpx.Response(500)

    with _mock_transport_app(
        tmp_path,
        handler,
        AI_MODE="offline",
        GEMINI_API_KEY="AIzaFakeKeyUnusedInOffline",
    ) as client:
        hdrs = _login_headers(client)
        st_before = client.get("/api/state").json()
        assert st_before["fan_on"] is False

        r = client.post(
            "/api/voice/command",
            json={"text": "Tell me an interesting astronomy fact"},
            headers=hdrs,
        ).json()
        assert external_called is False
        assert r["provider"] == "ollama"
        assert "Offline Ollama" in r["reply"]
        # Hardware/GPIO state must remain untouched despite AI text containing FAN_ON
        assert r["state"]["fan_on"] is False


def test_streaming_sse_and_private_chat_guard(tmp_path: Path):
    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "streamGenerateContent" in url:
            sse_body = (
                'data: {"candidates":[{"content":{"parts":[{"text":"Hello "}]}}]}\n\n'
                'data: {"candidates":[{"content":{"parts":[{"text":"Sir!"}]}}],"usageMetadata":{"promptTokenCount":5,"candidatesTokenCount":2,"totalTokenCount":7}}\n\n'
            ).encode("utf-8")
            return httpx.Response(200, content=sse_body, headers={"Content-Type": "text/event-stream"})
        return httpx.Response(404)

    with _mock_transport_app(
        tmp_path,
        handler,
        AI_MODE="online",
        AI_PREFERRED_PROVIDER="gemini",
        GEMINI_API_KEY="AIzaFakeStreamKey999",
    ) as client:
        hdrs = _login_headers(client)
        with client.stream(
            "POST",
            "/api/voice/stream",
            json={"text": "Explain Ohm's law briefly", "private_chat": True},
            headers=hdrs,
        ) as resp:
            assert resp.status_code == 200
            raw = resp.read().decode("utf-8")

        events = [
            json.loads(line[5:].strip())
            for line in raw.splitlines()
            if line.startswith("data:")
        ]
        chunks = [e["text"] for e in events if e.get("type") == "chunk"]
        done_ev = next(e for e in events if e.get("type") == "done")
        assert "".join(chunks) == "Hello Sir!"
        assert done_ev["provider"] == "gemini"
        assert done_ev["usage"]["total_tokens"] == 7
        assert done_ev["private_chat"] is True
        # Private chat was not written to SQLite history
        assert client.get("/api/voice/history").json()["items"] == []
