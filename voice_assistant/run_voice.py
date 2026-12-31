"""Desktop Push-to-Talk & Optional Wake-Word Runner for JARVIS AI."""

import argparse
import json
import sys
from pathlib import Path

import httpx

from backend.config import PROJECT_ROOT, get_settings
from backend.services.auth import create_access_token
from voice_assistant.assistant import NovaAssistant
from voice_assistant.wake_word import VoiceListener


def transcribe_vosk(pcm_int16_bytes: bytes, model_dir: Path, sample_rate: int = 16000) -> str:
    from vosk import KaldiRecognizer, Model

    model = Model(str(model_dir))
    rec = KaldiRecognizer(model, sample_rate)
    rec.AcceptWaveform(pcm_int16_bytes)
    res = json.loads(rec.FinalResult())
    return str(res.get("text", "")).strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="JARVIS AI Local Voice Client")
    parser.add_argument("--lang", choices=["en", "hi"], default="en", help="Offline Vosk language")
    parser.add_argument("--duration", type=float, default=4.0, help="Push-to-talk seconds")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000", help="Backend API base URL")
    args = parser.parse_args()

    settings = get_settings()
    assistant = NovaAssistant(settings)
    caps = assistant.capabilities()

    print("=== JARVIS AI Voice Client ===")
    print("TTS capabilities:", caps["tts"]["supported_languages"], "| Missing:", caps["tts"]["unsupported_languages"])
    print("STT available models:", caps["stt"]["available_languages"])
    if caps["stt"]["missing_models"]:
        print("STT missing models:", caps["stt"]["missing_models"])
        print("Note:", caps["stt"]["kannada_note"])

    model_rel = settings.nova_vosk_model_en if args.lang == "en" else settings.nova_vosk_model_hi
    model_dir = Path(model_rel) if Path(model_rel).is_absolute() else PROJECT_ROOT / model_rel

    use_vosk = model_dir.exists() and any(model_dir.iterdir())
    if not use_vosk:
        print(f"\n[INFO] Offline Vosk model for '{args.lang}' not found at: {model_dir}")
        print("[INFO] Falling back to interactive text-command prompt (type 'quit' to exit).")

    listener = VoiceListener(sample_rate=16000, muted=settings.nova_mic_muted)
    token = create_access_token(settings.admin_username, settings.secret_key)
    headers = {"Authorization": f"Bearer {token}"}

    while True:
        try:
            if use_vosk:
                cmd = input(f"\nPress [Enter] for {args.duration}s Push-to-Talk (or 'm' mute, 'q' quit): ").strip().lower()
                if cmd == "q":
                    break
                if cmd == "m":
                    listener.set_muted(not listener.muted)
                    print("Mic muted:" , listener.muted)
                    continue
                if listener.muted:
                    print("Microphone is muted. Press 'm' to unmute.")
                    continue
                print("Listening...")
                samples = listener.record_push_to_talk(args.duration)
                text = transcribe_vosk(samples.tobytes(), model_dir, 16000)
                print(f"Heard: {text!r}")
                if not text:
                    continue
            else:
                text = input("\nJARVIS Command (EN/KN/HI, or 'q' to quit): ").strip()
                if text.lower() == "q":
                    break
                if not text:
                    continue

            r = httpx.post(
                f"{args.api_url.rstrip('/')}/api/voice/command",
                json={"text": text, "source": "desktop_ptt" if use_vosk else "desktop_cli"},
                headers=headers,
                timeout=10.0,
            )
            r.raise_for_status()
            data = r.json()
            print(f"JARVIS ({data['language']} | {data['intent']}): {data['reply']}")
            assistant.tts.speak(data["reply"], language="en" if data["language"] not in ("en",) else data["language"])
        except KeyboardInterrupt:
            break
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
