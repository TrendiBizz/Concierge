"""Turn a voicemail recording into words, so the CRM enquiry and the owner's text/email say what the caller said.

Tries local on-device TinyASR first (zero audio leaves the server, zero API cost). If TinyASR is unavailable or
returns nothing, falls back to the configured LLM audio client. Never raises: with no key, a bad file or a refusal
it returns "" and the caller falls back to the plain "voicemail left" note + recording link.
"""
import asyncio
import base64
import logging

from . import llm, tinyasr_engine
from .config import get_settings

log = logging.getLogger("concierge.voicemail")
MAX_CHARS = 2000
PROMPT = ("Transcribe this voicemail exactly as spoken, in the language spoken. Output only the words said, "
          "no commentary. If there is no speech, output nothing.")


async def transcribe(wav: bytes, lang: str | None = None) -> str:
    if not wav:
        return ""
    if tinyasr_engine.is_available():
        try:
            local = await asyncio.to_thread(tinyasr_engine.transcribe_wav, wav, lang)
            if local:
                return " ".join(local.split())[:MAX_CHARS]
        except Exception:
            log.warning("local TinyASR voicemail transcription failed; falling back to LLM", exc_info=True)
    s = get_settings()
    if not s.effective_llm_key:
        return ""
    try:
        text = await llm.complete_audio(base64.b64encode(wav).decode(), PROMPT)
        return " ".join(text.split())[:MAX_CHARS]
    except Exception:
        log.warning("voicemail transcription failed; falling back to the recording link", exc_info=True)
        return ""
