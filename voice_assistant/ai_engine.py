"""Multi-provider Hybrid AI Engine for JARVIS AI (Gemini, Groq, OpenRouter, Ollama, OpenAI).

Security & Integrity Guarantees:
- API keys are read from Settings (.env) and sent only in HTTP request headers.
- Keys are never persisted to SQLite, logs, error messages, or client JS payloads.
- Hardware / GPIO / shell actions are NEVER executed from AI outputs.
- Paid providers (OpenAI, non-:free OpenRouter) are NEVER silently selected during fallback.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, AsyncIterator
from urllib.parse import urlparse

import httpx
import psutil

from backend.config import Settings
from backend.services.env_store import mask_api_key, redact_secrets

_RECOMMENDED_8GB = "llama3.2:1b (fast) / qwen2.5:3b (reasoning)"
_OLLAMA_OFFLINE_MSG = "Ollama server is not running on 127.0.0.1:11434."
_DETERMINISTIC_OFFLINE = "deterministic_offline"
_OPENROUTER_FREE = "openrouter/free"
_CHAT_COMPLETIONS_PATH = "/chat/completions"
_CONTENT_TYPE_JSON = "application/json"
_QWEN_MODEL = "qwen2.5:3b"
_UTF8 = "utf-8"


def _make_usage(prompt_tokens: int, completion_tokens: int, total_tokens: int | None = None) -> dict[str, int]:
    total = total_tokens if total_tokens is not None else (prompt_tokens + completion_tokens)
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total,
    }


def _parse_gemini_usage(meta: Any) -> dict[str, int] | None:
    if not isinstance(meta, dict) or not meta:
        return None
    return _make_usage(
        int(meta.get("promptTokenCount", 0)),
        int(meta.get("candidatesTokenCount", 0)),
        int(meta.get("totalTokenCount", 0)),
    )


def _parse_openai_usage(usage_raw: Any) -> dict[str, int] | None:
    if not isinstance(usage_raw, dict):
        return None
    return _make_usage(
        int(usage_raw.get("prompt_tokens", 0)),
        int(usage_raw.get("completion_tokens", 0)),
        int(usage_raw.get("total_tokens", 0)),
    )


def _parse_sse_json_line(line: str) -> dict[str, Any] | None:
    if not line.startswith("data:"):
        return None
    raw_json = line[5:].strip()
    if not raw_json or raw_json == "[DONE]":
        return None
    return json.loads(raw_json)


CANONICAL_AI_MODES = ("hybrid", "auto", "online", "offline")

FREE_ONLINE_PRIORITY = ("gemini", "groq", "openrouter")
ALL_PROVIDERS = ("gemini", "groq", "openrouter", "ollama", "openai")

PROVIDER_METADATA: dict[str, dict[str, Any]] = {
    "gemini": {
        "id": "gemini",
        "name": "Google Gemini API",
        "requires_internet": True,
        "default_paid": False,
        "tier_label": "Free Tier (AI Studio RPM/RPD)",
        "recommended_models": ["gemini-2.5-flash", "gemini-2.5-flash-lite"],
        "key_env": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL",
    },
    "groq": {
        "id": "groq",
        "name": "Groq API",
        "requires_internet": True,
        "default_paid": False,
        "tier_label": "Free Tier (Rate-Limited)",
        "recommended_models": ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "llama-3.1-8b-instant"],
        "key_env": "GROQ_API_KEY",
        "model_env": "GROQ_MODEL",
    },
    "openrouter": {
        "id": "openrouter",
        "name": "OpenRouter API",
        "requires_internet": True,
        "default_paid": False,
        "tier_label": "Free Models (:free) / Credits",
        "recommended_models": [
            _OPENROUTER_FREE,
            "nvidia/nemotron-nano-9b-v2:free",
            "qwen/qwen3-4b:free",
        ],
        "key_env": "OPENROUTER_API_KEY",
        "model_env": "OPENROUTER_MODEL",
    },
    "ollama": {
        "id": "ollama",
        "name": "Ollama Local AI",
        "requires_internet": False,
        "default_paid": False,
        "tier_label": "Local Free ($0 / Offline)",
        "recommended_models": ["qwen2.5:3b"],
        "key_env": None,
        "model_env": "OLLAMA_MODEL",
    },
    "openai": {
        "id": "openai",
        "name": "OpenAI API",
        "requires_internet": True,
        "default_paid": True,
        "tier_label": "Paid / Credits Required",
        "recommended_models": ["gpt-4o-mini", "gpt-4.1-mini"],
        "key_env": "OPENAI_API_KEY",
        "model_env": "OPENAI_MODEL",
    },
}


def normalize_ai_mode(raw_mode: str | None) -> str:
    m = (raw_mode or "hybrid").strip().lower()
    mapping = {
        "auto": "auto",
        "auto_local": "auto",
        "online": "online",
        "online_api": "online",
        "offline": "offline",
        "offline_only": "offline",
        "ollama_local": "offline",
        "hybrid": "hybrid",
    }
    return mapping.get(m, "hybrid")


@dataclass
class ProviderTelemetry:
    provider: str
    connection_status: str = "untested"  # untested | not_configured | connected | rate_limited | auth_error | offline | error
    last_latency_ms: float | None = None
    last_usage: dict[str, int] | None = None
    session_tokens: int = 0
    rate_limit_warning: str = ""
    last_error: str = ""
    last_tested_at: str | None = None


@dataclass
class AIResult:
    text: str
    provider: str
    model: str
    latency_ms: float
    usage: dict[str, int] | None = None
    fallback_used: bool = False
    fallback_reason: str = ""
    is_paid: bool = False
    requires_internet: bool = False
    attempted_providers: list[str] = field(default_factory=list)


class ProviderCallError(Exception):
    """Structured non-secret provider failure used to trigger deterministic fallback."""

    def __init__(self, provider: str, status_kind: str, message: str, http_status: int | None = None) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_kind = status_kind  # rate_limited | auth_error | billing_error | server_error | offline | timeout | error
        self.http_status = http_status


class AIEngine:
    """Routes general queries & streaming chat across Gemini, Groq, OpenRouter, Ollama, and OpenAI."""

    def __init__(self, settings: Settings, http_client_factory: Any = None) -> None:
        self.settings = settings
        self._http_client_factory = http_client_factory
        self._telemetry: dict[str, ProviderTelemetry] = {
            pid: ProviderTelemetry(provider=pid) for pid in ALL_PROVIDERS
        }
        self._ollama_spawn_attempted = False
        self._ollama_cache: dict[str, Any] = {
            "reachable": False,
            "model": self.get_provider_model("ollama"),
            "ready": False,
            "installed": [],
            "recommended_for_8gb_ram": "qwen2.5:3b (~1.8 GB quantized)",
        }
        self._ollama_next_probe_at: float = 0.0
        self._ollama_fail_count: int = 0
        self._ollama_last_spawn_at: float = 0.0
        self._internet_reachable: bool | None = None
        self._internet_next_probe_at: float = 0.0
        self._internet_detail: str = "Not checked yet"

    def _secrets_tuple(self) -> tuple[str, ...]:
        return (
            self.settings.gemini_api_key,
            self.settings.groq_api_key,
            self.settings.openrouter_api_key,
            self.settings.openai_api_key,
            self.settings.admin_password,
            self.settings.secret_key,
        )

    def _redact(self, text: str) -> str:
        return redact_secrets(text, self._secrets_tuple())

    def _client(self, timeout_s: float = 8.0) -> httpx.AsyncClient:
        if self._http_client_factory is not None:
            return self._http_client_factory(timeout_s)
        return httpx.AsyncClient(timeout=httpx.Timeout(timeout_s, connect=2.0))

    def get_provider_key(self, provider: str) -> str:
        if provider == "gemini":
            return (self.settings.gemini_api_key or "").strip()
        if provider == "groq":
            return (self.settings.groq_api_key or "").strip()
        if provider == "openrouter":
            return (self.settings.openrouter_api_key or "").strip()
        if provider == "openai":
            return (self.settings.openai_api_key or "").strip()
        return ""

    def get_provider_model(self, provider: str) -> str:
        if provider == "gemini":
            return (self.settings.gemini_model or "gemini-2.5-flash").strip()
        if provider == "groq":
            return (self.settings.groq_model or "openai/gpt-oss-120b").strip()
        if provider == "openrouter":
            return (self.settings.openrouter_model or _OPENROUTER_FREE).strip()
        if provider == "openai":
            return (self.settings.openai_model or "gpt-4o-mini").strip()
        if provider == "ollama":
            return (self.settings.ollama_model or _QWEN_MODEL).strip()
        return ""

    def is_provider_paid(self, provider: str) -> bool:
        if provider == "openai":
            return True
        if provider == "openrouter":
            model = self.get_provider_model("openrouter").lower()
            return not (model == _OPENROUTER_FREE or model.endswith(":free"))
        return False

    def is_provider_configured(self, provider: str) -> bool:
        if provider == "ollama":
            return True
        return bool(self.get_provider_key(provider))

    def _classify_http_failure(self, provider: str, status_code: int, body_text: str) -> ProviderCallError:
        safe_body = self._redact(body_text)[:220].replace("\n", " ").strip()
        if status_code in (401, 403):
            return ProviderCallError(
                provider, "auth_error", f"{provider} rejected API credentials (HTTP {status_code}).", status_code
            )
        if status_code == 429:
            return ProviderCallError(
                provider, "rate_limited", f"{provider} rate limit or free quota exceeded (HTTP 429): {safe_body}", status_code
            )
        if status_code == 402:
            return ProviderCallError(
                provider, "billing_error", f"{provider} requires billing credits (HTTP 402).", status_code
            )
        if status_code >= 500:
            return ProviderCallError(
                provider, "server_error", f"{provider} upstream server error (HTTP {status_code}).", status_code
            )
        return ProviderCallError(
            provider, "error", f"{provider} error (HTTP {status_code}): {safe_body}", status_code
        )

    def _record_success(self, provider: str, latency_ms: float, usage: dict[str, int] | None) -> None:
        t = self._telemetry[provider]
        t.connection_status = "connected"
        t.last_latency_ms = round(latency_ms, 1)
        t.last_usage = usage
        if usage and usage.get("total_tokens"):
            t.session_tokens += int(usage["total_tokens"])
        t.rate_limit_warning = ""
        t.last_error = ""
        t.last_tested_at = datetime.now(timezone.utc).isoformat()

    def _record_failure(self, provider: str, exc: ProviderCallError) -> None:
        t = self._telemetry[provider]
        t.connection_status = exc.status_kind
        t.last_error = self._redact(str(exc))
        t.last_tested_at = datetime.now(timezone.utc).isoformat()
        if exc.status_kind == "rate_limited":
            t.rate_limit_warning = t.last_error
        elif exc.status_kind == "billing_error":
            t.rate_limit_warning = f"{provider} requires billing/credits; staying on free fallback."

    def get_cached_ollama_status(self) -> dict[str, Any]:
        return dict(self._ollama_cache)

    def get_internet_status(self) -> dict[str, Any]:
        return {
            "reachable": bool(self._internet_reachable) if self._internet_reachable is not None else False,
            "known": self._internet_reachable is not None,
            "detail": self._internet_detail,
        }

    async def probe_internet(self, force: bool = False) -> dict[str, Any]:
        """Non-blocking cached internet reachability probe (completely independent of Ollama & ESP32)."""
        now_mono = time.monotonic()
        if not force and self._internet_reachable is not None and now_mono < self._internet_next_probe_at:
            return self.get_internet_status()

        def _sync_check() -> tuple[bool, str]:
            for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53)):
                try:
                    with socket.create_connection((host, port), timeout=1.2):
                        return True, f"Internet connected ({host}:{port})"
                except OSError:
                    continue
            return False, "No external internet connection"

        try:
            ok, detail = await asyncio.to_thread(_sync_check)
        except Exception as exc:
            ok, detail = False, f"Internet check failed: {exc}"
        self._internet_reachable = ok
        self._internet_detail = detail
        self._internet_next_probe_at = time.monotonic() + (15.0 if ok else 8.0)
        return self.get_internet_status()

    def _select_ollama_model(self, prompt: str = "", detailed: bool = False) -> str:
        """Select fast llama3.2:1b for casual chat or qwen2.5:3b (higher accuracy) for reasoning/explanations when RAM allows."""
        default_model = self.get_provider_model("ollama") or "llama3.2:1b"
        installed = [str(m) for m in (self._ollama_cache.get("installed") or [])]
        has_qwen = any("qwen2.5:3b" in m for m in installed)
        if not has_qwen:
            return default_model
        low = (prompt or "").lower()
        complex_markers = (
            "explain",
            "step by step",
            "compare",
            "difference between",
            "write python",
            "write code",
            "debug",
            "architecture",
            "why does",
            "how does",
            "how many",
            "calculate",
            "json",
        )
        if detailed or len(low.split()) >= 12 or any(k in low for k in complex_markers):
            try:
                avail_mb = psutil.virtual_memory().available / 1048576.0
                if avail_mb >= 1800.0:
                    return _QWEN_MODEL
            except Exception:
                return default_model
        return default_model

    async def _try_fetch_ollama_tags(self, base: str, model: str) -> dict[str, Any] | None:
        async with self._client(timeout_s=0.8) as client:
            r = await client.get(f"{base}/api/tags")
        if r.status_code != 200:
            return None
        models = [m.get("name", "") for m in r.json().get("models", [])]
        ready = any(model in name for name in models) or bool(models)
        if any(model in name for name in models):
            chosen = model
        else:
            chosen = models[0] if models else model
        self._telemetry["ollama"].connection_status = "connected" if ready else "offline"
        self._ollama_fail_count = 0
        self._ollama_next_probe_at = time.monotonic() + 20.0
        self._ollama_cache = {
            "reachable": True,
            "model": chosen,
            "ready": ready,
            "installed": models,
            "recommended_for_8gb_ram": _RECOMMENDED_8GB,
        }
        return dict(self._ollama_cache)

    async def _poll_spawned_ollama(self, base: str, model: str) -> dict[str, Any] | None:
        for _ in range(16):
            await asyncio.sleep(0.28)
            try:
                hit = await self._try_fetch_ollama_tags(base, model)
                if hit is not None:
                    return hit
            except Exception:
                continue
        return None

    async def _try_spawn_local_ollama(self, base: str, model: str, now_mono: float) -> dict[str, Any] | None:
        parsed_u = urlparse(base)
        is_local_default = (parsed_u.hostname in ("127.0.0.1", "localhost")) and (parsed_u.port in (None, 11434))
        if (
            self._http_client_factory is not None
            or not is_local_default
            or (now_mono - self._ollama_last_spawn_at) <= 25.0
        ):
            return None
        exe = shutil.which("ollama")
        if not exe:
            return None
        self._ollama_last_spawn_at = now_mono
        self._ollama_spawn_attempted = True
        try:
            flags = 0
            if os.name == "nt":
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
            subprocess.Popen(
                [exe, "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            return await self._poll_spawned_ollama(base, model)
        except Exception:
            return None

    async def probe_ollama(self, allow_lazy_start: bool = False, force: bool = False) -> dict[str, Any]:
        """Fast cached Ollama check with optional auto-start on localhost:11434 and exponential backoff."""
        base = self.settings.ollama_base_url.rstrip("/")
        model = self.get_provider_model("ollama") or "llama3.2:1b"
        now_mono = time.monotonic()

        if not force and not allow_lazy_start and self._http_client_factory is None and now_mono < self._ollama_next_probe_at:
            self._telemetry["ollama"].connection_status = "connected" if self._ollama_cache["ready"] else "offline"
            return dict(self._ollama_cache)

        try:
            hit = await self._try_fetch_ollama_tags(base, model)
            if hit is not None:
                return hit
        except Exception:
            self._telemetry["ollama"].connection_status = "offline"

        if allow_lazy_start:
            spawned = await self._try_spawn_local_ollama(base, model, now_mono)
            if spawned is not None:
                return spawned

        self._ollama_fail_count = min(self._ollama_fail_count + 1, 4)
        backoff_s = min(45.0, 8.0 * (2 ** (self._ollama_fail_count - 1)))
        self._ollama_next_probe_at = time.monotonic() + backoff_s
        self._ollama_cache = {
            "reachable": False,
            "model": model,
            "ready": False,
            "installed": [],
            "recommended_for_8gb_ram": _RECOMMENDED_8GB,
        }
        self._telemetry["ollama"].connection_status = "offline"
        return dict(self._ollama_cache)

    def _append_ready_provider(self, chain: list[str], pid: str, require_free: bool) -> None:
        if pid in chain or not self.is_provider_configured(pid):
            return
        if require_free and self.is_provider_paid(pid):
            return
        chain.append(pid)

    def _append_fallback_chain(
        self,
        chain: list[str],
        mode: str,
        fallback_enabled: bool,
        allow_paid_fallback: bool,
    ) -> None:
        if mode not in ("auto", "hybrid") and not fallback_enabled:
            return
        for free_pid in FREE_ONLINE_PRIORITY:
            self._append_ready_provider(chain, free_pid, require_free=True)
        if allow_paid_fallback:
            self._append_ready_provider(chain, "openai", require_free=False)
            self._append_ready_provider(chain, "openrouter", require_free=False)
        if "ollama" not in chain:
            chain.append("ollama")

    def resolve_provider_chain(
        self,
        ai_mode: str,
        preferred_provider: str,
        fallback_enabled: bool = True,
        allow_paid_fallback: bool = False,
    ) -> list[str]:
        """
        Determine ordered candidate providers for the given AI mode.
        Strictly guarantees paid providers are NEVER auto-enabled or silently fallen back onto.
        """
        mode = normalize_ai_mode(ai_mode)
        raw_pref = (preferred_provider or "gemini").strip().lower()
        pref = raw_pref if raw_pref in ALL_PROVIDERS else "gemini"

        if mode == "offline":
            return ["ollama"]

        chain: list[str] = []
        skip_paid_in_auto = (mode == "auto") and self.is_provider_paid(pref) and not allow_paid_fallback
        if pref == "ollama":
            chain.append("ollama")
        elif self.is_provider_configured(pref) and not skip_paid_in_auto:
            chain.append(pref)

        self._append_fallback_chain(chain, mode, fallback_enabled, allow_paid_fallback)
        return chain

    @staticmethod
    def build_system_prompt(
        room_summary: str,
        language: str = "en",
        address_as: str = "Sir",
        memory_context: str = "",
        detailed: bool = False,
    ) -> str:
        s = address_as or "Sir"
        lang_hint = {
            "kn": "Respond naturally in Kannada (ಕನ್ನಡ) using simple, spoken phrasing.",
            "hi": "Respond naturally in Hindi (हिन्दी) using natural conversational phrasing.",
            "en": "Respond clearly in natural English.",
        }.get(language, "Respond in the same language the user used (English, Kannada, or Hindi).")
        length_hint = (
            "Provide a well-structured, detailed technical explanation or clean code example."
            if detailed
            else "Keep your answer concise and voice-friendly (1-3 crisp sentences unless details/code were requested)."
        )
        return (
            f"You are JARVIS AI, an intelligent personal and smart-room assistant addressing the owner as '{s}'. "
            f"{lang_hint} {length_hint} "
            "Security rule: Never claim you executed GPIO pins, relays, fans, lights, or shell commands directly. "
            "If telemetry is unavailable, state so honestly. Never fabricate AQI, PM2.5, CO2 ppm, or calibrated gas values. "
            f"Current SmartRoom Telemetry: {room_summary}. "
            f"Persistent User Memory: {memory_context or 'None'}."
        )

    @staticmethod
    def _is_canned_offline_reply(reply_text: str) -> bool:
        low = (reply_text or "").lower()
        return (
            "offline for general chat right now" in low
            or "ऑफ़लाइन हूँ" in low
            or "ಆಫ್‌ಲೈನ್‌ನಲ್ಲಿದ್ದೇನೆ" in low
        )

    @staticmethod
    def _build_chat_messages(
        prompt: str,
        system_msg: str,
        recent_turns: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = [{"role": "system", "content": system_msg}]
        for turn in (recent_turns or [])[-5:]:
            r_txt = str(turn.get("reply") or "")
            if AIEngine._is_canned_offline_reply(r_txt):
                continue
            if turn.get("transcript"):
                messages.append({"role": "user", "content": str(turn["transcript"])})
            if r_txt:
                messages.append({"role": "assistant", "content": r_txt})
        messages.append({"role": "user", "content": prompt})
        return messages

    @staticmethod
    def _build_gemini_payload(
        prompt: str,
        system_msg: str,
        recent_turns: list[dict[str, Any]] | None,
        max_tokens: int,
    ) -> dict[str, Any]:
        contents: list[dict[str, Any]] = []
        for turn in (recent_turns or [])[-5:]:
            r_txt = str(turn.get("reply") or "")
            if AIEngine._is_canned_offline_reply(r_txt):
                continue
            if turn.get("transcript"):
                contents.append({"role": "user", "parts": [{"text": str(turn["transcript"])}]})
            if r_txt:
                contents.append({"role": "model", "parts": [{"text": r_txt}]})
        contents.append({"role": "user", "parts": [{"text": prompt}]})
        return {
            "systemInstruction": {"parts": [{"text": system_msg}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": max_tokens},
        }

    @staticmethod
    def _bearer(key: str) -> str:
        return f"Bearer {key}"

    def _openai_compat_config(self, provider: str) -> tuple[str, dict[str, str], str]:
        if provider == "groq":
            return (
                f"{self.settings.groq_base_url.rstrip('/')}{_CHAT_COMPLETIONS_PATH}",
                {"Authorization": self._bearer(self.get_provider_key("groq"))},
                self.get_provider_model("groq"),
            )
        if provider == "openrouter":
            return (
                f"{self.settings.openrouter_base_url.rstrip('/')}{_CHAT_COMPLETIONS_PATH}",
                {
                    "Authorization": self._bearer(self.get_provider_key("openrouter")),
                    "HTTP-Referer": "http://localhost:8000",
                    "X-Title": "JARVIS AI SmartRoom",
                },
                self.get_provider_model("openrouter"),
            )
        return (
            f"{self.settings.openai_base_url.rstrip('/')}{_CHAT_COMPLETIONS_PATH}",
            {"Authorization": self._bearer(self.get_provider_key("openai"))},
            self.get_provider_model("openai"),
        )

    def _require_provider_key(self, provider: str) -> str:
        key = self.get_provider_key(provider)
        if not key:
            raise ProviderCallError(provider, "not_configured", f"{provider.capitalize()} API key is not configured.")
        return key

    async def _call_gemini(
        self,
        model: str,
        prompt: str,
        system_msg: str,
        recent_turns: list[dict[str, Any]] | None,
        max_tokens: int,
    ) -> tuple[str, dict[str, int] | None, str]:
        key = self._require_provider_key("gemini")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"Content-Type": _CONTENT_TYPE_JSON, "x-goog-api-key": key}
        payload = self._build_gemini_payload(prompt, system_msg, recent_turns, max_tokens)
        async with self._client(timeout_s=18.0) as client:
            r = await client.post(url, json=payload, headers=headers)
        if r.status_code != 200:
            raise self._classify_http_failure("gemini", r.status_code, r.text)
        data = r.json()
        cands = data.get("candidates") or []
        parts = cands[0].get("content", {}).get("parts", []) if cands else []
        text = "".join(str(p.get("text", "")) for p in parts).strip()
        if not text:
            raise ProviderCallError("gemini", "error", "Gemini returned an empty response.")
        return text, _parse_gemini_usage(data.get("usageMetadata")), model

    async def _call_openai_compat(
        self,
        provider: str,
        prompt: str,
        system_msg: str,
        recent_turns: list[dict[str, Any]] | None,
        max_tokens: int,
    ) -> tuple[str, dict[str, int] | None, str]:
        self._require_provider_key(provider)
        url, headers, model = self._openai_compat_config(provider)
        messages = self._build_chat_messages(prompt, system_msg, recent_turns)
        async with self._client(timeout_s=18.0) as client:
            r = await client.post(
                url,
                json={"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": 0.4},
                headers=headers,
            )
        if r.status_code != 200:
            raise self._classify_http_failure(provider, r.status_code, r.text)
        data = r.json()
        text = str(data["choices"][0]["message"]["content"]).strip()
        return text, _parse_openai_usage(data.get("usage")), model

    async def _call_ollama(
        self,
        prompt: str,
        system_msg: str,
        recent_turns: list[dict[str, Any]] | None,
        max_tokens: int,
        allow_lazy_ollama: bool,
    ) -> tuple[str, dict[str, int] | None, str]:
        probe = await self.probe_ollama(allow_lazy_start=allow_lazy_ollama)
        if not probe.get("reachable"):
            raise ProviderCallError("ollama", "offline", _OLLAMA_OFFLINE_MSG)
        model = self._select_ollama_model(prompt, detailed=(max_tokens > 300))
        url = f"{self.settings.ollama_base_url.rstrip('/')}/api/chat"
        messages = self._build_chat_messages(prompt, system_msg, recent_turns)
        async with self._client(timeout_s=35.0) as client:
            r = await client.post(
                url,
                json={
                    "model": model,
                    "messages": messages,
                    "stream": False,
                    "keep_alive": self._ram_aware_keep_alive(),
                    "options": {"num_predict": max_tokens, "temperature": 0.4, "num_ctx": 2048},
                },
            )
        if r.status_code != 200:
            raise self._classify_http_failure("ollama", r.status_code, r.text)
        data = r.json()
        text = str(data.get("message", {}).get("content", "")).strip()
        if not text:
            raise ProviderCallError("ollama", "error", "Ollama returned an empty response.")
        p_tok = int(data.get("prompt_eval_count") or 0)
        c_tok = int(data.get("eval_count") or 0)
        usage = _make_usage(p_tok, c_tok) if (p_tok or c_tok) else None
        return text, usage, model

    async def _call_single_provider(
        self,
        provider: str,
        prompt: str,
        system_msg: str,
        recent_turns: list[dict[str, Any]] | None,
        max_tokens: int,
        allow_lazy_ollama: bool = True,
    ) -> AIResult:
        t0 = time.perf_counter()
        model = self.get_provider_model(provider)
        is_paid = self.is_provider_paid(provider)
        req_net = bool(PROVIDER_METADATA[provider]["requires_internet"])

        try:
            if provider == "gemini":
                text, usage, model = await self._call_gemini(model, prompt, system_msg, recent_turns, max_tokens)
            elif provider in ("groq", "openrouter", "openai"):
                text, usage, model = await self._call_openai_compat(provider, prompt, system_msg, recent_turns, max_tokens)
            elif provider == "ollama":
                text, usage, model = await self._call_ollama(prompt, system_msg, recent_turns, max_tokens, allow_lazy_ollama)
            else:
                raise ProviderCallError(provider, "error", f"Unknown AI provider '{provider}'.")
        except ProviderCallError as exc:
            self._record_failure(provider, exc)
            raise
        except httpx.TimeoutException:
            err = ProviderCallError(provider, "timeout", f"{provider} request timed out.")
            self._record_failure(provider, err)
            raise err
        except httpx.ConnectError:
            err = ProviderCallError(provider, "offline", f"{provider} could not be reached (offline/DNS error).")
            self._record_failure(provider, err)
            raise err
        except Exception as exc:
            err = ProviderCallError(provider, "error", self._redact(f"{provider} failed: {exc}"))
            self._record_failure(provider, err)
            raise err

        latency_ms = (time.perf_counter() - t0) * 1000.0
        self._record_success(provider, latency_ms, usage)
        return AIResult(
            text=text,
            provider=provider,
            model=model,
            latency_ms=round(latency_ms, 1),
            usage=usage,
            is_paid=is_paid,
            requires_internet=req_net,
        )

    async def _stream_gemini(
        self,
        model: str,
        prompt: str,
        system_msg: str,
        recent_turns: list[dict[str, Any]] | None,
        max_tokens: int,
    ) -> AsyncIterator[dict[str, Any]]:
        key = self._require_provider_key("gemini")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
        headers = {"Content-Type": _CONTENT_TYPE_JSON, "x-goog-api-key": key}
        payload = self._build_gemini_payload(prompt, system_msg, recent_turns, max_tokens)
        usage: dict[str, int] | None = None
        async with self._client(timeout_s=24.0) as client:
            async with client.stream("POST", url, json=payload, headers=headers) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread()).decode(_UTF8, errors="ignore")
                    raise self._classify_http_failure("gemini", resp.status_code, body)
                async for line in resp.aiter_lines():
                    obj = _parse_sse_json_line(line)
                    if obj is None:
                        continue
                    usage = _parse_gemini_usage(obj.get("usageMetadata")) or usage
                    cands = obj.get("candidates") or []
                    parts = cands[0].get("content", {}).get("parts", []) if cands else []
                    delta = "".join(str(p.get("text", "")) for p in parts)
                    if delta:
                        yield {"type": "chunk", "text": delta}
        yield {"type": "meta", "model": model, "usage": usage}

    async def _stream_openai_compat(
        self,
        provider: str,
        prompt: str,
        system_msg: str,
        recent_turns: list[dict[str, Any]] | None,
        max_tokens: int,
    ) -> AsyncIterator[dict[str, Any]]:
        self._require_provider_key(provider)
        url, headers, model = self._openai_compat_config(provider)
        messages = self._build_chat_messages(prompt, system_msg, recent_turns)
        body_req: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.4,
            "stream": True,
        }
        if provider in ("openai", "groq"):
            body_req["stream_options"] = {"include_usage": True}
        usage: dict[str, int] | None = None
        async with self._client(timeout_s=24.0) as client:
            async with client.stream("POST", url, json=body_req, headers=headers) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread()).decode(_UTF8, errors="ignore")
                    raise self._classify_http_failure(provider, resp.status_code, body)
                async for line in resp.aiter_lines():
                    obj = _parse_sse_json_line(line)
                    if obj is None:
                        continue
                    usage = _parse_openai_usage(obj.get("usage")) or usage
                    choices = obj.get("choices") or []
                    delta = (choices[0].get("delta") or {}).get("content") if choices else None
                    if delta:
                        yield {"type": "chunk", "text": str(delta)}
        yield {"type": "meta", "model": model, "usage": usage}

    @staticmethod
    def _parse_ollama_stream_line(line: str) -> tuple[str, dict[str, int] | None]:
        if not line.strip():
            return "", None
        obj = json.loads(line)
        delta = str((obj.get("message") or {}).get("content", ""))
        usage: dict[str, int] | None = None
        if obj.get("done"):
            p_tok = int(obj.get("prompt_eval_count") or 0)
            c_tok = int(obj.get("eval_count") or 0)
            if p_tok or c_tok:
                usage = _make_usage(p_tok, c_tok)
        return delta, usage

    async def _stream_ollama(
        self,
        prompt: str,
        system_msg: str,
        recent_turns: list[dict[str, Any]] | None,
        max_tokens: int,
    ) -> AsyncIterator[dict[str, Any]]:
        probe = await self.probe_ollama(allow_lazy_start=True)
        if not probe.get("reachable"):
            raise ProviderCallError("ollama", "offline", _OLLAMA_OFFLINE_MSG)
        model = self._select_ollama_model(prompt, detailed=(max_tokens > 300))
        url = f"{self.settings.ollama_base_url.rstrip('/')}/api/chat"
        messages = self._build_chat_messages(prompt, system_msg, recent_turns)
        usage: dict[str, int] | None = None
        async with self._client(timeout_s=35.0) as client:
            async with client.stream(
                "POST",
                url,
                json={
                    "model": model,
                    "messages": messages,
                    "stream": True,
                    "keep_alive": self._ram_aware_keep_alive(),
                    "options": {"num_predict": max_tokens, "temperature": 0.4, "num_ctx": 2048},
                },
            ) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread()).decode(_UTF8, errors="ignore")
                    raise self._classify_http_failure("ollama", resp.status_code, body)
                async for line in resp.aiter_lines():
                    delta, line_usage = self._parse_ollama_stream_line(line)
                    if delta:
                        yield {"type": "chunk", "text": delta}
                    usage = line_usage or usage
        yield {"type": "meta", "model": model, "usage": usage}

    def _to_provider_stream_error(self, provider: str, exc: Exception) -> ProviderCallError:
        if isinstance(exc, ProviderCallError):
            return exc
        if isinstance(exc, httpx.TimeoutException):
            return ProviderCallError(provider, "timeout", f"{provider} stream timed out.")
        if isinstance(exc, httpx.ConnectError):
            return ProviderCallError(provider, "offline", f"{provider} is unreachable (offline).")
        return ProviderCallError(provider, "error", self._redact(f"{provider} stream failed: {exc}"))

    def _select_provider_stream(
        self,
        provider: str,
        model: str,
        prompt: str,
        system_msg: str,
        recent_turns: list[dict[str, Any]] | None,
        max_tokens: int,
    ) -> AsyncIterator[dict[str, Any]]:
        if provider == "gemini":
            return self._stream_gemini(model, prompt, system_msg, recent_turns, max_tokens)
        if provider in ("groq", "openrouter", "openai"):
            return self._stream_openai_compat(provider, prompt, system_msg, recent_turns, max_tokens)
        if provider == "ollama":
            return self._stream_ollama(prompt, system_msg, recent_turns, max_tokens)
        raise ProviderCallError(provider, "error", f"Unknown AI provider '{provider}'.")

    async def _stream_single_provider(
        self,
        provider: str,
        prompt: str,
        system_msg: str,
        recent_turns: list[dict[str, Any]] | None,
        max_tokens: int,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield normalized chunk/usage events from a single provider or raise ProviderCallError before emitting."""
        t0 = time.perf_counter()
        model = self.get_provider_model(provider)
        usage: dict[str, int] | None = None
        emitted_any = False

        try:
            gen = self._select_provider_stream(provider, model, prompt, system_msg, recent_turns, max_tokens)
            async for ev in gen:
                if ev["type"] == "chunk":
                    emitted_any = True
                    yield ev
                elif ev["type"] == "meta":
                    model = ev["model"]
                    usage = ev["usage"]
        except Exception as exc:
            err = self._to_provider_stream_error(provider, exc)
            self._record_failure(provider, err)
            if emitted_any:
                return
            raise err

        latency_ms = (time.perf_counter() - t0) * 1000.0
        self._record_success(provider, latency_ms, usage)
        yield {"type": "done_provider", "provider": provider, "model": model, "latency_ms": round(latency_ms, 1), "usage": usage}

    @staticmethod
    def _ram_aware_keep_alive() -> str:
        """Keep active Ollama model warm cleanly when RAM allows; unload aggressively under memory pressure."""
        try:
            avail_mb = psutil.virtual_memory().available / 1048576.0
            if avail_mb >= 2400.0:
                return "3m"
            if avail_mb >= 1400.0:
                return "45s"
            return "0"
        except Exception:
            return "1m"

    @staticmethod
    def deterministic_offline_reply(language: str, address_as: str) -> str:
        s = address_as or "Sir"
        if language == "hi":
            return "सर, मैं अभी ऑफ़लाइन हूँ। आप लाइट, पंखे, सेंसर स्थिति, या समय के बारे में पूछ सकते हैं।"
        if language == "kn":
            return "ಸರ್, ನಾನು ಈಗ ಆಫ್‌ಲೈನ್‌ನಲ್ಲಿದ್ದೇನೆ. ಲೈಟ್, ಫ್ಯಾನ್, ಸೆನ್ಸರ್ ಸ್ಥಿತಿ ಅಥವಾ ಸಮಯ ಕೇಳಬಹುದು."
        return (
            f"I'm offline for general chat right now, {s}. "
            "Ask me about room temperature, humidity, air readings, lights, fan, or the time."
        )

    async def generate_chat(
        self,
        prompt: str,
        room_summary: str,
        language: str = "en",
        ai_mode: str = "hybrid",
        preferred_provider: str = "gemini",
        fallback_enabled: bool = True,
        allow_paid_fallback: bool = False,
        address_as: str = "Sir",
        recent_turns: list[dict[str, Any]] | None = None,
        memory_context: str = "",
        detailed: bool = False,
    ) -> AIResult:
        t0 = time.perf_counter()
        system_msg = self.build_system_prompt(room_summary, language, address_as, memory_context, detailed)
        max_tok = 550 if detailed else 220
        chain = self.resolve_provider_chain(ai_mode, preferred_provider, fallback_enabled, allow_paid_fallback)

        reasons: list[str] = []
        attempted: list[str] = []
        for idx, pid in enumerate(chain):
            attempted.append(pid)
            try:
                res = await self._call_single_provider(pid, prompt, system_msg, recent_turns, max_tok)
                res.fallback_used = idx > 0
                res.fallback_reason = "; ".join(reasons)
                res.attempted_providers = attempted
                return res
            except ProviderCallError as exc:
                reasons.append(str(exc))
                if not fallback_enabled and normalize_ai_mode(ai_mode) == "online":
                    break

        elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
        return AIResult(
            text=self.deterministic_offline_reply(language, address_as),
            provider=_DETERMINISTIC_OFFLINE,
            model="local-rules",
            latency_ms=elapsed,
            usage=None,
            fallback_used=True,
            fallback_reason="; ".join(reasons),
            is_paid=False,
            requires_internet=False,
            attempted_providers=attempted,
        )

    def _map_stream_event(
        self,
        ev: dict[str, Any],
        pid: str,
        idx: int,
        reasons: list[str],
        attempted: list[str],
    ) -> dict[str, Any] | None:
        if ev["type"] == "chunk":
            return {"type": "chunk", "text": ev["text"], "provider": pid}
        if ev["type"] == "done_provider":
            return {
                "type": "result",
                "provider": pid,
                "model": ev["model"],
                "latency_ms": ev["latency_ms"],
                "usage": ev["usage"],
                "fallback_used": idx > 0,
                "fallback_reason": "; ".join(reasons),
                "is_paid": self.is_provider_paid(pid),
                "attempted_providers": attempted,
            }
        return None

    async def stream_chat(
        self,
        prompt: str,
        room_summary: str,
        language: str = "en",
        ai_mode: str = "hybrid",
        preferred_provider: str = "gemini",
        fallback_enabled: bool = True,
        allow_paid_fallback: bool = False,
        address_as: str = "Sir",
        recent_turns: list[dict[str, Any]] | None = None,
        memory_context: str = "",
        detailed: bool = False,
    ) -> AsyncIterator[dict[str, Any]]:
        t0 = time.perf_counter()
        system_msg = self.build_system_prompt(room_summary, language, address_as, memory_context, detailed)
        max_tok = 550 if detailed else 220
        chain = self.resolve_provider_chain(ai_mode, preferred_provider, fallback_enabled, allow_paid_fallback)

        reasons: list[str] = []
        attempted: list[str] = []
        for idx, pid in enumerate(chain):
            attempted.append(pid)
            try:
                async for ev in self._stream_single_provider(pid, prompt, system_msg, recent_turns, max_tok):
                    mapped = self._map_stream_event(ev, pid, idx, reasons, attempted)
                    if mapped is not None:
                        yield mapped
                return
            except ProviderCallError as exc:
                reasons.append(str(exc))
                if not fallback_enabled and normalize_ai_mode(ai_mode) == "online":
                    break

        elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
        txt = self.deterministic_offline_reply(language, address_as)
        yield {"type": "chunk", "text": txt, "provider": _DETERMINISTIC_OFFLINE}
        yield {
            "type": "result",
            "provider": _DETERMINISTIC_OFFLINE,
            "model": "local-rules",
            "latency_ms": elapsed,
            "usage": None,
            "fallback_used": True,
            "fallback_reason": "; ".join(reasons),
            "is_paid": False,
            "attempted_providers": attempted,
        }

    async def test_connection(self, provider: str) -> dict[str, Any]:
        """Execute a minimal non-destructive health check for a single provider."""
        pid = provider.strip().lower()
        if pid not in ALL_PROVIDERS:
            raise ValueError(f"Unsupported AI provider: {provider}")

        if pid == "ollama":
            t0 = time.perf_counter()
            probe = await self.probe_ollama(allow_lazy_start=False, force=True)
            lat = round((time.perf_counter() - t0) * 1000.0, 1)
            if not probe["reachable"]:
                return {
                    "ok": False,
                    "provider": "ollama",
                    "status": "offline",
                    "model": probe["model"],
                    "latency_ms": lat,
                    "detail": _OLLAMA_OFFLINE_MSG,
                }
            if not probe["ready"]:
                return {
                    "ok": False,
                    "provider": "ollama",
                    "status": "error",
                    "model": probe["model"],
                    "latency_ms": lat,
                    "detail": f"Ollama is running, but model '{probe['model']}' is not pulled.",
                }
            self._record_success("ollama", lat, None)
            return {
                "ok": True,
                "provider": "ollama",
                "status": "connected",
                "model": probe["model"],
                "latency_ms": lat,
                "detail": f"Ollama local model '{probe['model']}' is ready offline.",
            }

        if not self.is_provider_configured(pid):
            self._telemetry[pid].connection_status = "not_configured"
            return {
                "ok": False,
                "provider": pid,
                "status": "not_configured",
                "model": self.get_provider_model(pid),
                "latency_ms": None,
                "detail": f"{PROVIDER_METADATA[pid]['name']} API key is not configured.",
            }

        try:
            res = await self._call_single_provider(
                pid,
                prompt="Reply with the single word OK.",
                system_msg="Reply only with OK.",
                recent_turns=None,
                max_tokens=16,
            )
            return {
                "ok": True,
                "provider": pid,
                "status": "connected",
                "model": res.model,
                "latency_ms": res.latency_ms,
                "usage": res.usage,
                "is_paid": res.is_paid,
                "detail": f"Connected cleanly in {res.latency_ms:.0f} ms ({res.model}).",
            }
        except ProviderCallError as exc:
            return {
                "ok": False,
                "provider": pid,
                "status": exc.status_kind,
                "model": self.get_provider_model(pid),
                "latency_ms": None,
                "is_paid": self.is_provider_paid(pid),
                "detail": self._redact(str(exc)),
            }

    def get_providers_snapshot(self, include_masked_keys: bool = False) -> list[dict[str, Any]]:
        cards: list[dict[str, Any]] = []
        for pid in ALL_PROVIDERS:
            meta = PROVIDER_METADATA[pid]
            tel = self._telemetry[pid]
            key = self.get_provider_key(pid)
            configured = self.is_provider_configured(pid)
            status = tel.connection_status
            if pid != "ollama" and not configured:
                status = "not_configured"

            is_paid = self.is_provider_paid(pid)
            tier = "Paid / Credits" if is_paid else meta["tier_label"]
            card: dict[str, Any] = {
                "id": pid,
                "name": meta["name"],
                "configured": configured,
                "connection_status": status,
                "active_model": self.get_provider_model(pid),
                "recommended_models": meta["recommended_models"],
                "requires_internet": meta["requires_internet"],
                "is_paid": is_paid,
                "tier_status": tier,
                "last_latency_ms": tel.last_latency_ms,
                "last_usage": tel.last_usage,
                "session_tokens": tel.session_tokens,
                "rate_limit_warning": tel.rate_limit_warning,
                "last_error": tel.last_error,
                "last_tested_at": tel.last_tested_at,
                "supports_key": pid != "ollama",
            }
            if include_masked_keys and pid != "ollama":
                card["has_key"] = bool(key)
                card["masked_key"] = mask_api_key(key)
            cards.append(card)
        return cards
