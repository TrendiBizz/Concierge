"""Provider-neutral voice session, tools and prompt.

`build_session` is the single contract shared by every vendor: the same instructions,
tool set and tenant lock go to Gemini Live and OpenAI Realtime. The vendor adapters live
in `voice_providers.py`; `mint_token` asks the registry for one instead of branching on
a name. Gemini-specific setup helpers remain here because the telephone bridge and the
Rust shell still speak that protocol.
"""

from . import db
from .config import get_settings
from .rag import build_system_prompt
from .tools import voice_tools
from .voice_providers import VoiceUnavailable, resolve_web_provider

GEMINI_VOICES = frozenset({
    "Aoede", "Charon", "Fenrir", "Kore", "Puck", "Leda", "Orus", "Zephyr",
})


COPY_DELIVERY_INSTRUCTIONS = (
    "\nIf the caller asks for a text copy or recording link, save their contact and permission with capture_lead. Read back the saved recipient and requested format, wait for yes, then use request_conversation_copy. It arranges delivery after the conversation ends; never claim it was already sent. If recording is unavailable, offer saved text instead."
)


def strip_additional_properties(schema):
    """Recursively strip 'additionalProperties' keys that Gemini Live rejects."""
    if isinstance(schema, dict):
        return {
            k: strip_additional_properties(v)
            for k, v in schema.items()
            if k != "additionalProperties"
        }
    if isinstance(schema, list):
        return [strip_additional_properties(item) for item in schema]
    return schema


def gemini_function_declarations(tools) -> list[dict]:
    """Convert flat tool specs into Gemini Live `functionDeclarations`."""
    declarations = []
    for tool in tools or ():
        if not isinstance(tool, dict) or not tool.get("name"):
            continue
        decl = {
            "name": tool["name"],
            "description": tool.get("description", ""),
        }
        params = strip_additional_properties(tool.get("parameters"))
        if isinstance(params, dict) and params.get("properties"):
            decl["parameters"] = params
        declarations.append(decl)
    return declarations


def resolve_voice_name(requested: str | None, fallback: str | None = None) -> str:
    if requested in GEMINI_VOICES:
        return requested
    if fallback in GEMINI_VOICES:
        return fallback
    return "Aoede"


def build_session(tenant: dict, *, website=False, copy_delivery=False) -> dict:
    """Build the Gemini Live voice session descriptor shared by website voice and telephony."""
    settings = get_settings()
    can_deliver = website or copy_delivery
    voice_name = resolve_voice_name(tenant.get("voice"), settings.gemini_live_voice or settings.voice_default)
    return {
        "model": settings.gemini_live_model,
        "voice": voice_name,
        "gemini_voice": voice_name,
        "thinking_level": settings.gemini_thinking_level,
        "instructions": build_system_prompt(tenant, None, channel="voice") + (
            COPY_DELIVERY_INSTRUCTIONS if can_deliver else ""),
        "tools": voice_tools(tenant, website=can_deliver),
    }


def build_gemini_setup(session: dict, *, silence_duration_ms: int | None = None,
                       prefix_padding_ms: int | None = None) -> dict:
    """Build a Gemini Live `BidiGenerateContentSetup` object from a session dict."""
    settings = get_settings()
    voice_name = resolve_voice_name(
        session.get("gemini_voice") or session.get("voice"),
        settings.gemini_live_voice or settings.voice_default,
    )
    generation_config: dict = {
        "responseModalities": ["AUDIO"],
        "speechConfig": {
            "voiceConfig": {
                "prebuiltVoiceConfig": {"voiceName": voice_name},
            },
        },
    }
    thinking_level = session.get("thinking_level") or settings.gemini_thinking_level
    if thinking_level:
        generation_config["thinkingConfig"] = {"thinkingLevel": thinking_level}

    realtime_input: dict = {
        "activityHandling": "START_OF_ACTIVITY_INTERRUPTS",
    }
    if silence_duration_ms is not None or prefix_padding_ms is not None:
        vad: dict = {}
        if prefix_padding_ms is not None:
            vad["prefixPaddingMs"] = prefix_padding_ms
        if silence_duration_ms is not None:
            vad["silenceDurationMs"] = silence_duration_ms
        realtime_input["automaticActivityDetection"] = vad

    setup: dict = {
        "model": session.get("model") or settings.gemini_live_model,
        "generationConfig": generation_config,
        "realtimeInputConfig": realtime_input,
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
        "contextWindowCompression": {"slidingWindow": {}},
    }
    instructions = session.get("instructions")
    if instructions:
        setup["systemInstruction"] = {"parts": [{"text": instructions}]}
    declarations = gemini_function_declarations(session.get("tools"))
    if declarations:
        setup["tools"] = [{"functionDeclarations": declarations}]
    return setup


def _extract_token(data: dict) -> str | None:
    """Extract the ephemeral token name returned by Google's `v1alpha/auth_tokens`."""
    if isinstance(data.get("name"), str) and data["name"].strip():
        return data["name"].strip()
    if isinstance(data.get("token"), str) and data["token"].strip():
        return data["token"].strip()
    return None


async def mint_token(tenant: dict) -> dict:
    """Mint one single-use credential for the website microphone.

    The provider is chosen by the registry (`WEB_VOICE_PROVIDER`, or `auto`), not by a
    vendor branch here. Every provider receives the same `build_session` descriptor.
    """
    settings = get_settings()
    # Resolve the vendor before touching the database: a missing key must fail fast with the
    # env var name, exactly as the old per-vendor check did.
    provider = resolve_web_provider(settings)
    if not tenant["voice_enabled"]:
        raise VoiceUnavailable("Voice is disabled for this site")

    used = await db.pool().fetchval(
        "SELECT count(*) FROM voice_tokens WHERE tenant_id = $1 AND minted_at > now() - interval '1 day'",
        tenant["id"],
    )
    if used >= tenant["voice_daily_limit"]:
        raise VoiceUnavailable("Daily voice limit reached")

    session = build_session(tenant, website=True)
    return await provider.mint(tenant, session, settings)
