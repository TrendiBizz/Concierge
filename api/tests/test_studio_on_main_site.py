"""Studio lives on the main site: https://trendibizz.com/studio/ (moved from concierge.trendibizz.com, 2026-12-04).

Jo: Studio is an integral part of the site, so it must not sit on a separate address. The move must not
sign owners out, must not break webhooks or OAuth callbacks the providers have registered on the old
host, and must keep token-carrying app paths out of the website's access log.
"""
import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
CADDY = (ROOT / "scripts" / "vps" / "Caddyfile").read_text()
PORTAL = ROOT / "web" / "portal" / "src"


def _block(name: str) -> str:
    start = CADDY.index("@" + name + " {")
    return CADDY[start:CADDY.index("}", start)]


def test_the_main_site_serves_studio_and_its_api():
    app = _block("studioapp")
    assert "host trendibizz.com" in app
    for path in ("/studio", "/studio/*", "/owner/*", "/quote/*", "/invoice/*", "/booking/*", "/receipt/*"):
        assert f" {path} " in app + " ", path
    # the app routes must win over the static website, which would answer them 404
    assert CADDY.index("handle @studioapp") < CADDY.index("handle @website")
    handler = CADDY[CADDY.index("handle @studioapp"):CADDY.index("@website host")]
    assert "reverse_proxy api:8000" in handler


def test_webhooks_and_callbacks_stay_where_providers_have_them():
    app = _block("studioapp")
    assert "/webhooks/" not in app and "/integrations/" not in app
    owner = _block("owner")
    assert "host concierge.trendibizz.com" in owner
    for path in ("/webhooks/stripe", "/owner/*", "/studio/*", "/integrations/*/callback"):
        assert path in owner


def test_token_paths_are_not_written_to_the_website_access_log():
    assert "log_skip @studioapp" in CADDY


def test_the_old_install_page_redirects_but_the_old_studio_still_loads():
    old = _block("oldinstall")
    assert "host concierge.trendibizz.com" in old and "/studio/install" in old
    assert "redir @oldinstall https://trendibizz.com/studio/install 301" in CADDY
    # Studio itself must not be redirected by the proxy: its own script carries the sign-in across
    assert not re.search(r"redir \S+ https://trendibizz\.com/studio/? ", CADDY)


def test_the_old_address_carries_the_sign_in_with_a_ticket_not_the_session():
    move = (PORTAL / "moveHost.ts").read_text()
    assert "OLD_HOST = 'concierge.trendibizz.com'" in move
    assert "NEW_ORIGIN = 'https://trendibizz.com'" in move
    assert "fetch('/owner/auth/install-ticket'" in move
    assert "'#invite=' + ticket" in move
    # the stored session token is sent as a header, never put into the new URL
    assert "target + token" not in move and "#invite=' + token" not in move
    main = (PORTAL / "main.tsx").read_text()
    assert "if (!leaveOldHost()) createRoot(" in main


def test_links_the_api_sends_point_at_the_main_site():
    from app.config import Settings
    s = Settings(_env_file=None)
    assert s.onboarding_url == "https://trendibizz.com/studio"
    assert s.owner_portal_url == "https://trendibizz.com/owner-ui"
    assert s.stripe_portal_return_url == "https://trendibizz.com/studio/"


def test_receipt_links_use_the_studio_origin_not_the_chat_host(monkeypatch):
    """PUBLIC_BASE_URL is the chat host in production, which has no /receipt route: links were dead."""
    from app import platform_billing
    sent = {}

    async def enqueue(tenant, kind, channel, to, body, **kw):
        sent["body"] = body

    monkeypatch.setattr(platform_billing, "get_settings", lambda: SimpleNamespace(
        public_base_url="https://chat.trendibizz.com", owner_portal_url="https://trendibizz.com/owner-ui"))
    monkeypatch.setattr(platform_billing.outbox, "enqueue", enqueue)
    asyncio.run(platform_billing.email_invoice({
        "tenant_id": 1, "public_token": "tok123", "amount_cents": 4900, "currency": "NZD",
        "number": "INV-1", "customer_email": "a@example.com"}))
    assert "https://trendibizz.com/receipt/tok123" in sent["body"]


def test_the_website_links_to_studio_on_its_own_host():
    site = ROOT / "website"
    stale = [p.name for p in site.rglob("*.html") if "concierge.trendibizz.com/studio/\"" in p.read_text()]
    assert not stale, stale
    assert 'href="https://trendibizz.com/studio/"' in (site / "pricing.html").read_text()


# ---- the session lives in an httpOnly cookie, not in storage the marketing scripts can read ----
def test_session_token_prefers_a_real_bearer_and_falls_back_to_the_cookie():
    from app.owner_auth import session_token
    assert session_token("Bearer realtoken", "fromcookie") == "realtoken"
    assert session_token("Bearer cookie", "fromcookie") == "fromcookie"
    assert session_token("", "fromcookie") == "fromcookie"
    assert session_token("Basic x", "") == ""


def _client(monkeypatch):
    from fastapi.testclient import TestClient
    from app import owner_auth
    from app.main import app
    app.dependency_overrides[owner_auth.current_user] = lambda: {"id": 1, "tenant_id": 1, "email": "o@x.nz", "role": "owner"}
    return TestClient(app, base_url="https://trendibizz.com"), app, owner_auth


def test_the_session_cookie_is_httponly_secure_and_strict(monkeypatch):
    client, app, _ = _client(monkeypatch)
    try:
        response = client.post("/owner/auth/cookie", headers={"Authorization": "Bearer abc123token"})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("concierge_session=abc123token")
    for flag in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
        assert flag in cookie, flag


def test_sign_out_ends_the_cookie_session_and_clears_it(monkeypatch):
    client, app, owner_auth = _client(monkeypatch)
    ended = []

    async def logout(token):
        ended.append(token)
    monkeypatch.setattr(owner_auth, "logout", logout)
    client.cookies.set("concierge_session", "sess999")
    try:
        response = client.post("/owner/auth/logout", headers={"Authorization": "Bearer cookie", "Origin": "https://trendibizz.com"})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert ended == ["sess999"]
    assert 'concierge_session=""' in response.headers["set-cookie"] or "Max-Age=0" in response.headers["set-cookie"]


def test_a_cross_site_page_cannot_use_the_cookie(monkeypatch):
    client, app, _ = _client(monkeypatch)
    client.cookies.set("concierge_session", "sess999")
    try:
        response = client.post("/owner/auth/logout", headers={"Authorization": "Bearer cookie", "Origin": "https://evil.example"})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 403


def test_studio_keeps_only_the_word_cookie_in_storage():
    api = (PORTAL / "api.ts").read_text()
    assert "fetch('/owner/auth/cookie'" in api and "COOKIE_BEARER = 'cookie'" in api
    app = (PORTAL / "App.tsx").read_text()
    assert "secureSession(value).then" in app
    assert "if (token && token !== COOKIE_BEARER) setToken(token);" in app
