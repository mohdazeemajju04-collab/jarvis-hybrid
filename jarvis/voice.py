"""Voice helpers for Hybrid Jarvis (Windows offline SAPI TTS + optional mic STT)."""

from __future__ import annotations

import os
import subprocess
from typing import Any


def speak_offline(text: str, rate: int = 0) -> dict[str, Any]:
    """Speak text offline using Windows built-in System.Speech (zero pip deps)."""
    clean = (text or "").strip()
    if not clean:
        return {"ok": False, "error": "Empty text"}
    rate = max(-5, min(int(rate or 0), 5))
    env = os.environ.copy()
    # Pass text via environment variable to avoid any PowerShell quoting/injection issues.
    env["JARVIS_SPEAK_TEXT"] = clean[:800]
    env["JARVIS_SPEAK_RATE"] = str(rate)
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Rate = [int]$env:JARVIS_SPEAK_RATE; "
        "$s.Speak($env:JARVIS_SPEAK_TEXT)"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            env=env,
            timeout=30,
            check=True,
            capture_output=True,
        )
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": f"Offline TTS failed: {exc}"}


def listen_mic_once(language: str = "hi-IN", timeout: int = 6) -> dict[str, Any]:
    """Optional microphone capture using SpeechRecognition if installed."""
    try:
        import speech_recognition as sr  # type: ignore[import-not-found]
    except ImportError:
        return {
            "ok": False,
            "error": (
                "CLI microphone requires optional packages: pip install SpeechRecognition PyAudio. "
                "Tip: The web dashboard (scripts/start_jarvis.bat) has built-in Hindi/English voice "
                "with zero extra installs!"
            ),
        }

    recognizer = sr.Recognizer()
    try:
        with sr.Microphone() as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.4)
            audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=12)
        text = recognizer.recognize_google(audio, language=language)
        return {"ok": True, "text": text, "language": language}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
