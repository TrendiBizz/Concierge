"""The voice layer is provider-neutral: `auto` picks a ready vendor, explicit still wins."""
import pytest

from pydantic import ValidationError

from app import voice_providers
from app.config import Settings, phone_voice_ready


def _settings(**kw):
    return Settings(_env_file=None, **kw)


def test_auto_uses_gemini_when_both_keys_exist():
    provider = voice_providers.resolve_web_provider(
        _settings(web_voice_provider="auto", gemini_api_key="g", openai_api_key="o"))
    assert provider.name == "gemini_live"
    assert provider.protocol == "gemini-live"


def test_auto_falls_back_to_openai_when_gemini_has_no_key():
    provider = voice_providers.resolve_web_provider(
        _settings(web_voice_provider="auto", gemini_api_key="", openai_api_key="o"))
    assert provider.name == "openai_realtime"
    assert provider.protocol == "openai-realtime"


def test_auto_order_is_configurable():
    provider = voice_providers.resolve_web_provider(
        _settings(web_voice_provider="auto", web_voice_provider_order="openai_realtime,gemini_live",
                  gemini_api_key="g", openai_api_key="o"))
    assert provider.name == "openai_realtime"


def test_auto_reports_every_vendor_it_tried():
    with pytest.raises(voice_providers.VoiceUnavailable) as error:
        voice_providers.resolve_web_provider(
            _settings(web_voice_provider="auto", gemini_api_key="", openai_api_key=""))
    assert "gemini_live" in str(error.value) and "openai_realtime" in str(error.value)


def test_explicit_provider_wins_and_missing_key_names_the_env_var():
    provider = voice_providers.resolve_web_provider(
        _settings(web_voice_provider="openai_realtime", gemini_api_key="g", openai_api_key="o"))
    assert provider.name == "openai_realtime"
    with pytest.raises(voice_providers.VoiceUnavailable, match="OPENAI_API_KEY"):
        voice_providers.resolve_web_provider(
            _settings(web_voice_provider="openai_realtime", gemini_api_key="g", openai_api_key=""))


def test_unknown_provider_is_rejected_without_silently_falling_back():
    with pytest.raises(ValidationError):
        _settings(web_voice_provider="some_vendor", gemini_api_key="g")
    with pytest.raises(voice_providers.VoiceUnavailable, match="Unknown web voice provider"):
        voice_providers._resolve(
            _settings(gemini_api_key="g"), "some_vendor", "gemini_live", "gemini_live", "web")


def test_phone_auto_uses_the_same_registry_and_readiness():
    settings = _settings(phone_voice_provider="auto", phone_receptionist_enabled=True,
                         gemini_api_key="", openai_api_key="o")
    assert voice_providers.resolve_phone_provider(settings).name == "openai_realtime"
    assert phone_voice_ready(settings) is True
    with pytest.raises(voice_providers.VoiceUnavailable):
        voice_providers.resolve_phone_provider(
            _settings(phone_voice_provider="auto", gemini_api_key="", openai_api_key=""))


def test_provider_status_exposes_protocol_and_readiness_for_operators():
    status = voice_providers.provider_status(
        _settings(web_voice_provider="auto", gemini_api_key="g", openai_api_key=""))
    assert status["web"]["resolved"] == "gemini_live"
    assert status["providers"]["gemini_live"]["ready"] is True
    assert status["providers"]["openai_realtime"]["ready"] is False
    assert {p["protocol"] for p in status["providers"].values()} == {"gemini-live", "openai-realtime"}
