"""
Windows System Tray background service for JARVIS AI Voice Assistant.

Runs cleanly even when the browser dashboard is closed, enforces a single-instance
lock so duplicate microphone listeners never collide, supports Push-to-Talk and
continuous 'Hey JARVIS' wake-word detection with a 10-minute (600s) active session,
and addresses the user as 'Sir'.
"""

from __future__ import annotations

import argparse
import logging
import os
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageDraw
import pystray

from backend.config import PROJECT_ROOT, get_settings
from backend.services.auth import create_access_token
from voice_assistant.assistant import NovaAssistant
from voice_assistant.command_parser import strip_wake_word
from voice_assistant.wake_word import VoiceListener

stage_log = logging.getLogger("jarvis.voice_stage")


def _build_orb_icon(color_hex: str) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), fill=color_hex, outline="#e2e8f0", width=3)
    draw.ellipse((18, 18, 46, 46), fill="#ffffff")
    return img


class NovaTrayService:
    def __init__(self, api_url: str = "http://127.0.0.1:8000", lang: str = "en") -> None:
        self.settings = get_settings()
        self.api_url = api_url.rstrip("/")
        self.lang = lang
        self.assistant = NovaAssistant(self.settings)
        self.listener = VoiceListener(sample_rate=16000, muted=self.settings.nova_mic_muted)
        self.continuous_enabled: bool = bool(self.settings.nova_wake_word_enabled)
        self.session_active: bool = False
        self.session_expires_mono: float = 0.0
        self._stop_event = threading.Event()
        self._lock_path: Path = PROJECT_ROOT / "data" / ".voice_tray.lock"
        self._lock_fh: Any = None
        self._icon: Any = None
        self._token = create_access_token(self.settings.admin_username, self.settings.secret_key)
        self._headers = {"Authorization": f"Bearer {self._token}"}

    def acquire_single_instance(self) -> bool:
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fh = open(self._lock_path, "a+")
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            fh.seek(0)
            fh.truncate()
            fh.write(str(os.getpid()))
            fh.flush()
            self._lock_fh = fh
            return True
        except Exception:
            return False

    def release_single_instance(self) -> None:
        if self._lock_fh is not None:
            try:
                if os.name == "nt":
                    import msvcrt

                    self._lock_fh.seek(0)
                    msvcrt.locking(self._lock_fh.fileno(), msvcrt.LK_UNLCK, 1)
            except Exception:
                pass
            try:
                self._lock_fh.close()
            except Exception:
                pass
            self._lock_fh = None

    def _update_tray_visual(self, status: str) -> None:
        if not self._icon:
            return
        colors = {
            "idle": "#0284c7",
            "listening": "#10b981",
            "speaking": "#f59e0b",
            "muted": "#ef4444",
        }
        try:
            self._icon.icon = _build_orb_icon(colors.get(status, "#0284c7"))
            self._icon.title = f"JARVIS AI — {status.upper()}"
        except Exception:
            pass

    def _dispatch_transcript(self, text: str, source: str, *, stt_ms: float = 0.0) -> None:
        t0 = time.perf_counter()
        r = httpx.post(
            f"{self.api_url}/api/voice/command",
            json={"text": text, "source": source, "language": self.lang},
            headers=self._headers,
            timeout=12.0,
        )
        r.raise_for_status()
        data = r.json()
        api_ms = (time.perf_counter() - t0) * 1000.0
        ui_action = data.get("ui_action")
        if ui_action == "open_dashboard":
            webbrowser.open(self.api_url)
        elif ui_action == "show_history":
            webbrowser.open(f"{self.api_url}/#history")
        elif ui_action == "export_report":
            webbrowser.open(f"{self.api_url}/api/history/export.csv?limit=1000")
        elif ui_action == "stop_speaking":
            self.assistant.tts.stop()
            self.listener.close_followup_window()
            self._update_tray_visual("muted" if self.listener.muted else "idle")
            return

        sess = data.get("session") or {}
        self.session_active = bool(sess.get("active", False))
        rem_s = float(sess.get("remaining_s") or 0)
        self.session_expires_mono = (time.monotonic() + rem_s) if self.session_active else 0.0

        reply = data.get("reply", "")
        tts_ms = 0.0
        if reply:
            self._update_tray_visual("speaking")
            t_tts = time.perf_counter()
            self.assistant.tts.speak(reply, language=data.get("language", self.lang))
            tts_ms = (time.perf_counter() - t_tts) * 1000.0
        stage_log.info(
            "voice_pipeline source=%s intent=%s stt_ms=%.1f api_ms=%.1f tts_ms=%.1f",
            source, data.get("intent"), stt_ms, api_ms, tts_ms,
        )
        self._update_tray_visual("muted" if self.listener.muted else "idle")

    def _check_local_session_timeout(self) -> None:
        if self.session_active and time.monotonic() >= self.session_expires_mono:
            self.session_active = False
            self.session_expires_mono = 0.0
            try:
                httpx.post(f"{self.api_url}/api/session/sleep", headers=self._headers, timeout=3.0)
            except Exception:
                pass
            self._update_tray_visual("speaking")
            self.assistant.tts.speak("Sir, I am entering standby mode.", language="en")
            self._update_tray_visual("idle")

    def run_push_to_talk(self, duration_seconds: float = 4.0) -> dict[str, Any]:
        if self.listener.muted:
            return {"ok": False, "reason": "Microphone muted"}
        self._update_tray_visual("listening")
        try:
            samples = self.listener.record_push_to_talk(
                duration_seconds=duration_seconds,
                busy_check=self.assistant.tts.is_audio_busy,
            )
            stt_res = self.assistant.stt.transcribe_pcm16(samples.tobytes(), language=self.lang)
            text = stt_res.get("text", "")
            if text:
                self._dispatch_transcript(text, "tray_ptt")
            return {"ok": True, "transcript": text, "rms": self.listener.rms_level(samples)}
        finally:
            self._update_tray_visual("muted" if self.listener.muted else "idle")

    def _wake_loop(self) -> None:
        while not self._stop_event.is_set():
            self._check_local_session_timeout()
            if not self.continuous_enabled or self.listener.muted or self.assistant.tts.is_audio_busy():
                time.sleep(0.35)
                continue
            try:
                self._update_tray_visual("listening")
                samples = self.listener.record_push_to_talk(
                    duration_seconds=2.8,
                    busy_check=self.assistant.tts.is_audio_busy,
                )
                if not self.listener.is_speech_present(samples):
                    continue
                oww_hit = False
                try:
                    for idx in range(0, len(samples), 1280):
                        chunk = samples[idx : idx + 1280]
                        if chunk.size >= 1280 and self.assistant.wake_detector.detect_frame(chunk):
                            oww_hit = True
                            break
                except Exception:
                    oww_hit = False
                t_stt = time.perf_counter()
                stt_res = self.assistant.stt.transcribe_pcm16(samples.tobytes(), language=self.lang)
                stt_ms = (time.perf_counter() - t_stt) * 1000.0
                text = stt_res.get("text", "")
                if not text and not oww_hit:
                    continue
                if oww_hit and not self.session_active and (not text or not self.listener.detect_wake_phrase(text, self.settings.nova_wake_word)):
                    self._dispatch_transcript(f"Hey Jarvis {text}".strip(), "tray_openwakeword", stt_ms=stt_ms)
                elif self.session_active or self.listener.in_followup_window():
                    self._dispatch_transcript(text, "tray_session", stt_ms=stt_ms)
                elif self.listener.detect_wake_phrase(text, self.settings.nova_wake_word):
                    _, cleaned = strip_wake_word(text, self.settings.nova_wake_word)
                    if not cleaned:
                        self._dispatch_transcript("Hey Jarvis", "tray_wake_word", stt_ms=stt_ms)
                    else:
                        self._dispatch_transcript(text, "tray_wake_word", stt_ms=stt_ms)
            except Exception:
                # Graceful recovery on transient microphone or network errors
                time.sleep(1.5)

    def run(self) -> int:
        if not self.acquire_single_instance():
            print("[WARN] JARVIS Tray Service is already running cleanly in another process.")
            return 0

        wake_thread = threading.Thread(target=self._wake_loop, name="JarvisTrayWakeLoop", daemon=True)
        wake_thread.start()

        def on_open(icon, item):
            webbrowser.open(self.api_url)

        def on_ptt(icon, item):
            threading.Thread(target=self.run_push_to_talk, daemon=True).start()

        def on_toggle_cont(icon, item):
            self.continuous_enabled = not self.continuous_enabled

        def on_toggle_mute(icon, item):
            self.listener.set_muted(not self.listener.muted)
            self._update_tray_visual("muted" if self.listener.muted else "idle")

        def on_stop_tts(icon, item):
            self.assistant.tts.stop()
            self._update_tray_visual("muted" if self.listener.muted else "idle")

        def on_quit(icon, item):
            self._stop_event.set()
            self.assistant.tts.stop()
            icon.stop()

        menu = pystray.Menu(
            pystray.MenuItem("Open JARVIS Dashboard", on_open),
            pystray.MenuItem("Push-to-Talk (4s)", on_ptt),
            pystray.MenuItem(
                "Continuous 'Hey JARVIS' Wake Word",
                on_toggle_cont,
                checked=lambda item: self.continuous_enabled,
            ),
            pystray.MenuItem(
                "Mute Microphone",
                on_toggle_mute,
                checked=lambda item: self.listener.muted,
            ),
            pystray.MenuItem("Stop Speaking", on_stop_tts),
            pystray.MenuItem("Exit Tray Service", on_quit),
        )
        self._icon = pystray.Icon("jarvis_ai", _build_orb_icon("#0284c7"), "JARVIS AI — STANDBY", menu)
        try:
            self._icon.run()
        finally:
            self._stop_event.set()
            self.release_single_instance()
        return 0


JarvisTrayService = NovaTrayService


def main() -> int:
    parser = argparse.ArgumentParser(description="JARVIS AI Windows System Tray Service")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000", help="Backend API URL")
    parser.add_argument("--lang", choices=["en", "hi"], default="en", help="Offline Vosk language")
    parser.add_argument("--self-test", action="store_true", help="Verify lock, mic probe, TTS & exit")
    args = parser.parse_args()

    svc = NovaTrayService(api_url=args.api_url, lang=args.lang)
    if args.self_test:
        locked = svc.acquire_single_instance()
        try:
            mics = VoiceListener.list_input_devices()
            caps = svc.assistant.capabilities()
            print("TRAY_SELF_TEST:", {
                "lock_acquired": locked,
                "input_mics_count": len(mics),
                "stt_ready": caps["stt"]["available_languages"],
                "tts_voices": [v["name"] for v in caps["tts"]["installed_voices"]],
                "local_ai": caps["local_ai"],
            })
            return 0 if locked and mics else 1
        finally:
            svc.release_single_instance()
    return svc.run()


if __name__ == "__main__":
    raise SystemExit(main())
