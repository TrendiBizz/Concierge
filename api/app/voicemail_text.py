"""Turn a voicemail recording into words, so the CRM enquiry and the owner's text/email say what the caller said.

Uses the same Gemini OpenAI-compatible client as the chat (audio input). It never raises: with no key, a bad
file or a model refusal it returns "" and the caller falls back to the plain "voicemail left" note + recording link.
The recording is private customer audio; it goes only to the business's configured AI provider, as live calls already do.
"""
import base64
import logging

from . import llm
from .config import get_settings

log = logging.getLogger("concierge.voicemail")
MAX_CHARS = 2000
PROMPT = ("Transcribe this voicemail exactly as spoken, in the language spoken. Output only the words said, "
          "no commentary. If there is no speech, output nothing.")


async def transcribe(wav: bytes) -> str:
    s = get_settings()
    if not s.effective_llm_key or not wav:
        return ""
    try:
        r = await llm.client().chat.completions.create(
            model=s.chat_model, temperature=0, max_tokens=700,
            messages=[{"role": "user", "content": [
                {"type": "text", "text": PROMPT},
                {"type": "input_audio", "input_audio": {"data": base64.b64encode(wav).decode(), "format": "wav"}}]}])
        return " ".join((r.choices[0].message.content or "").split())[:MAX_CHARS]
    except Exception:
        log.warning("voicemail transcription failed; falling back to the recording link", exc_info=True)
        return ""
