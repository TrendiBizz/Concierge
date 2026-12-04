"""The Quick Setup page and the server must agree on field names (found by walking a real signup, 2026-12-04):
the page read `website`/`owner_notify_email` (server sends `site_url`/`notify_email`), so it never prefilled and
Save & Launch blanked the stored website; it sent `launch: true` (server field is `launched`), so launched_at was never set."""
import re
from pathlib import Path

from app.routers import owner_portal

SRC = Path(__file__).resolve().parents[2] / "web" / "portal" / "src"


def test_quick_setup_uses_the_servers_field_names():
    hub = (SRC / "OnboardingHub.tsx").read_text()
    assert "launched: true" in hub and not re.search(r"\blaunch: true", hub)
    assert "b.site_url" in hub and "b.notify_email" in hub and "b.notify_phone" in hub
    assert "site_url: website.trim()," not in hub, "an empty website box must not overwrite the stored website"
    assert "launched" in owner_portal.OnboardingProgressUpdate.model_fields


def test_invite_page_finishes_sign_in_even_if_its_effect_reruns():
    app = (SRC / "App.tsx").read_text()
    block = app[app.index("function Invite("):app.index("if (!failed)")]
    assert "cancelled" not in block, "ignoring the result of a spent invite link leaves the owner on 'Signing you in…' forever"
