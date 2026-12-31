"""Multilingual Text-to-Speech: Edge Neural TTS + Offline Piper Neural WAV + Dedicated COM STA SAPI5 Worker."""

from __future__ import annotations

import ctypes
import importlib.util
import io
import os
import queue
import re
import threading
import time
import wave
from pathlib import Path
from typing import Any

import pyttsx3

from backend.config import PROJECT_ROOT

NEURAL_VOICES: dict[str, dict[str, str]] = {
    "en": {"male": "en-IN-PrabhatNeural", "female": "en-IN-NeerjaNeural"},
    "hi": {"male": "hi-IN-MadhurNeural", "female": "hi-IN-SwaraNeural"},
    "kn": {"male": "kn-IN-GaganNeural", "female": "kn-IN-SapnaNeural"},
}

PIPER_MODELS: dict[str, dict[str, Any]] = {
    "male": {
        "name": "en_US-ryan-low",
        "onnx": PROJECT_ROOT / "models" / "piper" / "en_US-ryan-low.onnx",
        "license": "CC BY-NC-SA 4.0 (RyanSpeech)",
    },
    "female": {
        "name": "en_US-amy-low",
        "onnx": PROJECT_ROOT / "models" / "piper" / "en_US-amy-low.onnx",
        "license": "Apache-2.0 / CC BY (Mycroft Mimic3)",
    },
}

_BRACKET_TAG_RE = re.compile(r"\[[a-z0-9_:-]{2,40}\]", flags=re.IGNORECASE)
_URL_RE = re.compile(r"https?://\S+", flags=re.IGNORECASE)
_MD_RE = re.compile(r"[`*_#>~]+")


def clean_text_for_speech(text: str) -> str:
    """Strip internal intent tags, markdown formatting, URLs, and raw JSON syntax before speaking."""
    s = str(text or "").strip()
    if not s:
        return ""
    s = _BRACKET_TAG_RE.sub(" ", s)
    s = _URL_RE.sub("link", s)
    s = _MD_RE.sub(" ", s)
    s = s.replace("{", " ").replace("}", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


class _SapiSpeechWorker:
    """Single dedicated Windows COM STA worker thread so SAPI5 pyttsx3 works safely from any caller thread."""

    def __init__(self) -> None:
        self._jobs: queue.Queue[tuple[dict[str, Any], threading.Event, dict[str, Any]] | None] = queue.Queue()
        self._active_engine: Any = None
        self._cancel_seq: int = 0
        self._thread = threading.Thread(target=self._run, name="JarvisSapiWorker", daemon=True)
        self._thread.start()

    @staticmethod
    def _co_init() -> None:
        if os.name == "nt":
            try:
                # COINIT_APARTMENTTHREADED (0x2) required for SAPI5 COM safety
                ctypes.windll.ole32.CoInitializeEx(None, 0x2)
            except Exception:
                pass

    @staticmethod
    def _co_uninit() -> None:
        if os.name == "nt":
            try:
                ctypes.windll.ole32.CoUninitialize()
            except Exception:
                pass

    def _run(self) -> None:
        self._co_init()
        try:
            while True:
                item = self._jobs.get()
                if item is None:
                    break
                job, done_ev, out = item
                if job["seq"] < self._cancel_seq:
                    out["spoken"] = False
                    out["reason"] = "Speech stopped."
                    done_ev.set()
                    continue
                engine = None
                try:
                    engine = pyttsx3.init()
                    self._active_engine = engine
                    if job.get("voice_id"):
                        engine.setProperty("voice", job["voice_id"])
                    engine.setProperty("rate", int(job["rate"]))
                    engine.setProperty("volume", float(job["volume"]))
                    engine.say(job["text"])
                    engine.runAndWait()
                    out["spoken"] = True
                except Exception as exc:
                    out["spoken"] = False
                    out["reason"] = str(exc)
                finally:
                    self._active_engine = None
                    if engine is not None:
                        try:
                            engine.stop()
                        except Exception:
                            pass
                    done_ev.set()
        finally:
            self._co_uninit()

    def speak_blocking(self, *, text: str, voice_id: str | None, rate: int, volume: float) -> dict[str, Any]:
        done_ev = threading.Event()
        out: dict[str, Any] = {}
        self._jobs.put(
            ({"seq": self._cancel_seq, "text": text, "voice_id": voice_id, "rate": rate, "volume": volume}, done_ev, out)
        )
        done_ev.wait(timeout=45.0)
        return out

    def stop(self) -> None:
        self._cancel_seq += 1
        eng = self._active_engine
        if eng is not None:
            try:
                eng.stop()
            except Exception:
                pass


class OfflineTTS:
    """
    Hybrid Speech Synthesizer:
      - Online Neural Edge TTS: en-IN-PrabhatNeural (Male) / en-IN-NeerjaNeural (Female)
      - Offline Neural Piper TTS (cached ONNX): en_US-ryan-low (Male) / en_US-amy-low (Female)
      - Offline Windows SAPI5 STA Worker: Microsoft David (Male) & Microsoft Zira (Female)
      - Echo Guard: Tracks active playback + 0.7s cooldown so mic never captures self-speech
    """

    _shared_sapi_worker: _SapiSpeechWorker | None = None
    _shared_sapi_lock = threading.Lock()
    _piper_cache: dict[str, Any] = {}

    def __init__(
        self,
        enabled: bool = True,
        rate: int = 170,
        volume: float = 0.9,
        voice_gender: str = "male",
        speech_speed: float = 1.0,
    ) -> None:
        self.enabled = enabled
        self.base_rate = rate
        self.speech_speed = max(0.7, min(1.5, float(speech_speed)))
        self.volume = max(0.0, min(1.0, float(volume)))
        self.voice_gender = voice_gender if voice_gender in ("male", "female") else "male"
        self._lock = threading.Lock()
        self._supported_languages: set[str] = set()
        self._voices_info: list[dict[str, Any]] = []
        self._male_voice_id: str | None = None
        self._female_voice_id: str | None = None
        self.is_speaking: bool = False
        self.cooldown_until: float = 0.0
        self.last_error: str = ""
        self._probe_voices()

    @classmethod
    def _get_sapi_worker(cls) -> _SapiSpeechWorker:
        with cls._shared_sapi_lock:
            if cls._shared_sapi_worker is None:
                cls._shared_sapi_worker = _SapiSpeechWorker()
            return cls._shared_sapi_worker

    @staticmethod
    def _piper_available() -> bool:
        return importlib.util.find_spec("piper") is not None and any(
            m["onnx"].exists() for m in PIPER_MODELS.values()
        )

    def _probe_voices(self) -> None:
        try:
            engine = pyttsx3.init()
            voices = engine.getProperty("voices") or []
            for v in voices:
                name = str(getattr(v, "name", ""))
                vid = str(getattr(v, "id", ""))
                gender = str(getattr(v, "gender", "") or "")
                langs = [str(x) for x in (getattr(v, "languages", []) or [])]
                low = (name + " " + gender + " " + " ".join(langs)).lower()
                is_female = "female" in low or "zira" in low or "swara" in low or "neerja" in low
                is_male = ("male" in low or "david" in low or "mark" in low or "prabhat" in low) and not is_female
                self._voices_info.append(
                    {
                        "id": vid,
                        "name": name,
                        "gender": "female" if is_female else ("male" if is_male else "unknown"),
                        "requires_internet": False,
                    }
                )
                if is_male and self._male_voice_id is None:
                    self._male_voice_id = vid
                if is_female and self._female_voice_id is None:
                    self._female_voice_id = vid
                if "english" in low or "en-" in low or "en_" in low:
                    self._supported_languages.add("en")
                if "hindi" in low or "hi-" in low or "hi_" in low:
                    self._supported_languages.add("hi")
                if "kannada" in low or "kn-" in low or "kn_" in low:
                    self._supported_languages.add("kn")
            engine.stop()
        except Exception as exc:
            self._voices_info = []
            self.last_error = str(exc)
        if self._piper_available():
            self._supported_languages.add("en")

    def is_audio_busy(self) -> bool:
        return self.is_speaking or (time.monotonic() < self.cooldown_until)

    def stop(self) -> None:
        self._get_sapi_worker().stop()
        self.is_speaking = False
        self.cooldown_until = time.monotonic() + 0.35

    def _select_voice_id(self, gender: str | None = None) -> str | None:
        g = (gender or self.voice_gender).lower()
        if g == "female" and self._female_voice_id:
            return self._female_voice_id
        return self._male_voice_id or self._female_voice_id

    def capabilities(self) -> dict[str, Any]:
        piper_models = {
            g: {
                "name": meta["name"],
                "installed": meta["onnx"].exists(),
                "license": meta["license"],
                "requires_internet": False,
            }
            for g, meta in PIPER_MODELS.items()
        }
        return {
            "enabled": self.enabled,
            "selected_gender": self.voice_gender,
            "speech_speed": self.speech_speed,
            "default_volume": self.volume,
            "preferred_male_voice": self._male_voice_id,
            "preferred_female_voice": self._female_voice_id,
            "installed_voices": self._voices_info,
            "supported_languages": sorted(self._supported_languages),
            "unsupported_languages": [
                lang for lang in ("en", "hi", "kn") if lang not in self._supported_languages
            ],
            "online_neural_voices": {
                lang: {
                    "male": {"voice": pair["male"], "requires_internet": True},
                    "female": {"voice": pair["female"], "requires_internet": True},
                }
                for lang, pair in NEURAL_VOICES.items()
            },
            "piper_installed": self._piper_available(),
            "piper_voices": piper_models,
            "privacy_disclosure": (
                "Online Edge Neural voices (en-IN-PrabhatNeural / en-IN-NeerjaNeural) send reply text to "
                "Microsoft speech servers when online speech is enabled. Offline Piper & SAPI5 keep text 100% local."
            ),
        }

    def speak(
        self,
        text: str,
        language: str = "en",
        volume: float | None = None,
        gender: str | None = None,
        speed: float | None = None,
    ) -> dict[str, Any]:
        if not self.enabled:
            return {"spoken": False, "reason": "TTS disabled in settings."}
        clean = clean_text_for_speech(text)
        if not clean:
            return {"spoken": False, "reason": "Nothing speakable."}
        target_lang = language if language in self._supported_languages else ("en" if "en" in self._supported_languages else language)
        if target_lang not in self._supported_languages:
            return {
                "spoken": False,
                "reason": (
                    f"No offline TTS voice installed for '{language}'. "
                    f"Offline languages: {sorted(self._supported_languages)}."
                ),
            }
        vol = self.volume if volume is None else max(0.0, min(1.0, float(volume)))
        spd = self.speech_speed if speed is None else max(0.7, min(1.5, float(speed)))
        vid = self._select_voice_id(gender)
        with self._lock:
            self.is_speaking = True
            try:
                res = self._get_sapi_worker().speak_blocking(
                    text=clean,
                    voice_id=vid,
                    rate=int(self.base_rate * spd),
                    volume=vol,
                )
            finally:
                self.is_speaking = False
                self.cooldown_until = time.monotonic() + 0.7
        if not res.get("spoken"):
            self.last_error = str(res.get("reason") or "Unknown SAPI5 playback error")
            return {"spoken": False, "language": target_lang, "reason": self.last_error, "requires_internet": False}
        self.last_error = ""
        return {
            "spoken": True,
            "language": target_lang,
            "voice": vid,
            "gender": gender or self.voice_gender,
            "requires_internet": False,
        }

    @classmethod
    def synthesize_piper_wav(cls, text: str, gender: str = "male", speed: float = 1.0) -> bytes:
        """Synthesize natural offline WAV bytes via locally cached MIT/CC Piper ONNX voices."""
        from piper import PiperVoice, SynthesisConfig

        clean = clean_text_for_speech(text)
        if not clean:
            raise ValueError("Nothing speakable.")
        g = "female" if (gender or "").lower() == "female" else "male"
        meta = PIPER_MODELS[g]
        onnx_path: Path = meta["onnx"]
        if not onnx_path.exists():
            alt = PIPER_MODELS["male"]["onnx"] if g == "female" else PIPER_MODELS["female"]["onnx"]
            if not alt.exists():
                raise FileNotFoundError(f"Piper model missing at {onnx_path}")
            onnx_path = alt

        voice = cls._piper_cache.get(str(onnx_path))
        if voice is None:
            # Keep at most 1 Piper voice loaded on 8-16GB systems unless swapped
            cls._piper_cache.clear()
            voice = PiperVoice.load(str(onnx_path))
            cls._piper_cache[str(onnx_path)] = voice

        len_scale = 1.0 / max(0.7, min(1.5, float(speed)))
        syn_cfg = SynthesisConfig(length_scale=len_scale)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            voice.synthesize_wav(clean, wf, syn_config=syn_cfg)
        return buf.getvalue()

    @staticmethod
    async def synthesize_neural_mp3(
        text: str,
        language: str = "en",
        gender: str = "male",
        speed: float = 1.0,
    ) -> bytes:
        """Free Microsoft Edge Neural TTS (requires internet; supports EN/HI/KN Male & Female)."""
        import edge_tts

        clean = clean_text_for_speech(text)
        if not clean:
            raise ValueError("Nothing speakable.")
        lang_pair = NEURAL_VOICES.get(language, NEURAL_VOICES["en"])
        voice = lang_pair["female"] if gender == "female" else lang_pair["male"]
        pct = int(round((max(0.7, min(1.5, float(speed))) - 1.0) * 100))
        rate_str = f"{pct:+d}%"
        comm = edge_tts.Communicate(text=clean, voice=voice, rate=rate_str)
        buf = io.BytesIO()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                buf.write(chunk["data"])
        return buf.getvalue()
