"""Tests for local-first TinyASR voicemail transcription in Concierge."""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from app import tinyasr_engine, voicemail_text


def _synth_wav(text: str) -> bytes:
    if not shutil.which("say") or not shutil.which("ffmpeg"):
        pytest.skip("say or ffmpeg not available")
    with tempfile.TemporaryDirectory() as td:
        aiff = Path(td) / "in.aiff"
        wav = Path(td) / "out.wav"
        subprocess.run(["say", "-o", str(aiff), text], check=True)
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(aiff), "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return wav.read_bytes()


def test_tinyasr_transcribes_voicemail_without_llm_key(monkeypatch):
    assert tinyasr_engine.is_available()
    wav = _synth_wav("Hi, please call me back tomorrow morning.")

    # Even with no LLM key configured, local TinyASR transcribes the voicemail.
    monkeypatch.setattr(
        voicemail_text,
        "get_settings",
        lambda: type("S", (), {"effective_llm_key": ""})(),
    )
    called_llm = False

    async def boom(*a, **k):
        nonlocal called_llm
        called_llm = True
        return "should not be called"

    monkeypatch.setattr(voicemail_text.llm, "complete_audio", boom)
    text = asyncio.run(voicemail_text.transcribe(wav))
    assert not called_llm
    assert "call me back" in text.lower()
    assert "tomorrow" in text.lower()


def test_voicemail_falls_back_to_llm_when_tinyasr_disabled(monkeypatch):
    monkeypatch.setenv("TINYASR_DISABLED", "1")
    assert not tinyasr_engine.is_available()
    monkeypatch.setattr(
        voicemail_text,
        "get_settings",
        lambda: type("S", (), {"effective_llm_key": "k"})(),
    )

    async def fake_llm(b64, prompt):
        return "  fallback transcript  "

    monkeypatch.setattr(voicemail_text.llm, "complete_audio", fake_llm)
    assert asyncio.run(voicemail_text.transcribe(b"RIFFfakewav")) == "fallback transcript"


def test_tinyasr_available_languages_and_resolution():
    langs = tinyasr_engine.available_languages()
    assert "en" in langs
    eng = tinyasr_engine.get_engine()
    assert eng is not None
    assert eng.resolve_lang("en-NZ") == "en"
    assert eng.resolve_lang("unknown-lang") == "en"
    if "es" in langs:
        assert eng.resolve_lang("es") == "es"
