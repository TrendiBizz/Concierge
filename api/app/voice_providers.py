"""Vendor-neutral voice provider registry.

A provider is a small adapter: it says whether it is configured, mints the credential
the browser or the telephone bridge needs, gives the phone WebSocket URL, and names
the wire protocol the browser must speak. `voice.mint_token`, `asterisk_bridge` and
the widget ask this module instead of branching on a vendor name.

Adding a provider is one adapter class plus one `PROVIDERS` entry. `WEB_VOICE_PROVIDER=auto`
(or `PHONE_VOICE_PROVIDER=auto`) picks the first ready provider in
`WEB_VOICE_PROVIDER_ORDER`, so losing one vendor's key does not take voice down.

Both adapters must return the same session shape from `voice.build_session`; that is
what keeps the prompt, tool set, tenant lock and limits identical across vendors.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging

import httpx

from . import db
from .config import get_settings

log = logging.getLogger("concierge.voice")


class VoiceUnavailable(RuntimeError):
    pass


def _order(raw: str, default: str) -> list[str]:
    names = [part.strip() for part in (raw or default).split(",") if part.strip()]
    return list(dict.fromkeys(names))


class VoiceProvider:
    """One realtime voice vendor."""

    name = ""
    protocol = ""
    label = ""
    env_var = ""

    def ready(self, settings) -> bool:
        raise NotImplementedError

    async def mint(self, tenant: dict, session: dict, settings) -> dict:
        raise NotImplementedError

    def phone_connection(self, settings) -> tuple[str, dict]:
        """URL and extra headers for a server-side WebSocket to this provider."""
        raise NotImplementedError

    def public(self, settings) -> dict:
        return {"name": self.name, "protocol": self.protocol, "label": self.label,
                "ready": self.ready(settings)}


class GeminiLiveProvider(VoiceProvider):
    name = "gemini_live"
    protocol = "gemini-live"
    label = "Google Gemini Live"
    env_var = "GEMINI_API_KEY"

    def ready(self, settings) -> bool:
        return bool((getattr(settings, "gemini_api_key", "") or "").strip())

    async def mint(self, tenant: dict, session: dict, settings) -> dict:
        from . import voice  # lazy: voice imports this module at load time

        setup = voice.build_gemini_setup(session)
        ttl = max(60, int(settings.voice_token_ttl_seconds))
        now = datetime.now(timezone.utc)
        expire_time = (now + timedelta(seconds=max(ttl, 600))).isoformat().replace("+00:00", "Z")
        new_session_expire = (now + timedelta(seconds=ttl)).isoformat().replace("+00:00", "Z")
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                settings.gemini_auth_tokens_endpoint,
                json={
                    "uses": 1,
                    "expireTime": expire_time,
                    "newSessionExpireTime": new_session_expire,
                    "bidiGenerateContentSetup": setup,
                },
            )
        if resp.status_code >= 400:
            log.error("Gemini auth_tokens failed: %s %s", resp.status_code, resp.text[:300])
            raise VoiceUnavailable("Voice service rejected the request")
        token = voice._extract_token(resp.json())
        if not token:
            log.error("Could not find a token in the Gemini auth_tokens response keys: %s",
                      list(resp.json().keys()))
            raise VoiceUnavailable("Voice service returned an unexpected response")
        await db.pool().execute("INSERT INTO voice_tokens (tenant_id) VALUES ($1)", tenant["id"])
        return {"provider": self.name, "protocol": self.protocol, "token": token,
                "url": settings.gemini_constrained_ws_url, "model": session["model"],
                "session": session}

    def phone_connection(self, settings) -> tuple[str, dict]:
        return settings.gemini_ws_url, {}


class OpenAIRealtimeProvider(VoiceProvider):
    name = "openai_realtime"
    protocol = "openai-realtime"
    label = "OpenAI Realtime"
    env_var = "OPENAI_API_KEY"

    def ready(self, settings) -> bool:
        return bool((getattr(settings, "openai_api_key", "") or "").strip())

    async def mint(self, tenant: dict, session: dict, settings) -> dict:
        from . import voice_openai

        ttl = max(60, int(settings.voice_token_ttl_seconds))
        requested_voice = tenant.get("voice")
        session = {**session, "model": settings.openai_realtime_model,
                   "voice": requested_voice if requested_voice in voice_openai.OPENAI_VOICES
                   else settings.openai_realtime_voice}
        body = voice_openai.web_client_secret_body(
            session, ttl_seconds=ttl,
            transcribe_model=settings.openai_realtime_transcribe_model,
            turn=settings.openai_turn_detection)
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                settings.openai_client_secrets_url, json=body,
                headers={"Authorization": f"Bearer {settings.openai_api_key.strip()}"})
        if resp.status_code >= 400:
            log.error("OpenAI client_secrets failed: %s %s", resp.status_code, resp.text[:300])
            raise VoiceUnavailable("Voice service rejected the request")
        data = resp.json()
        token = data.get("value") if isinstance(data.get("value"), str) else None
        if not token:
            log.error("No client secret in OpenAI response keys: %s", list(data.keys()))
            raise VoiceUnavailable("Voice service returned an unexpected response")
        await db.pool().execute("INSERT INTO voice_tokens (tenant_id) VALUES ($1)", tenant["id"])
        return {"provider": self.name, "protocol": self.protocol, "token": token,
                "url": settings.openai_realtime_ws_url, "model": session["model"],
                "session": session}

    def phone_connection(self, settings) -> tuple[str, dict]:
        from . import voice_openai

        return voice_openai.ws_request(settings)


PROVIDERS: dict[str, VoiceProvider] = {
    GeminiLiveProvider.name: GeminiLiveProvider(),
    OpenAIRealtimeProvider.name: OpenAIRealtimeProvider(),
}

WEB_ORDER_DEFAULT = "gemini_live,openai_realtime"
PHONE_ORDER_DEFAULT = "gemini_live,openai_realtime"


def resolve_web_provider(settings) -> VoiceProvider:
    return _resolve(settings, getattr(settings, "web_voice_provider", "auto"),
                    getattr(settings, "web_voice_provider_order", WEB_ORDER_DEFAULT),
                    WEB_ORDER_DEFAULT, "web")


def resolve_phone_provider(settings, requested: str | None = None) -> VoiceProvider:
    return _resolve(settings, requested or getattr(settings, "phone_voice_provider", "gemini_live"),
                    getattr(settings, "phone_voice_provider_order", PHONE_ORDER_DEFAULT),
                    PHONE_ORDER_DEFAULT, "phone")


def _resolve(settings, requested: str, order: str, default_order: str, channel: str) -> VoiceProvider:
    name = (requested or "").strip()
    if name and name != "auto":
        provider = PROVIDERS.get(name)
        if not provider:
            raise VoiceUnavailable(f"Unknown {channel} voice provider: {name}")
        if not provider.ready(settings):
            raise VoiceUnavailable(f"{provider.label} is not configured ({provider.env_var})")
        return provider
    tried = _order(order, default_order)
    for candidate in tried:
        provider = PROVIDERS.get(candidate)
        if provider and provider.ready(settings):
            return provider
    raise VoiceUnavailable(
        "No voice provider is configured (tried " + ", ".join(tried) + ")")


def provider_status(settings) -> dict:
    """Machine-readable status for readiness pages and operators."""
    return {
        "web": {"setting": getattr(settings, "web_voice_provider", "auto"),
                "resolved": _resolved_name(resolve_web_provider, settings),
                "order": _order(getattr(settings, "web_voice_provider_order", WEB_ORDER_DEFAULT),
                                WEB_ORDER_DEFAULT)},
        "phone": {"setting": getattr(settings, "phone_voice_provider", "gemini_live"),
                  "resolved": _resolved_name(resolve_phone_provider, settings),
                  "order": _order(getattr(settings, "phone_voice_provider_order", PHONE_ORDER_DEFAULT),
                                  PHONE_ORDER_DEFAULT)},
        "providers": {name: provider.public(settings) for name, provider in PROVIDERS.items()},
    }


def _resolved_name(resolver, settings) -> str | None:
    try:
        return resolver(settings).name
    except VoiceUnavailable:
        return None


def ready_provider_names(settings) -> list[str]:
    return [name for name, provider in PROVIDERS.items() if provider.ready(settings)]
