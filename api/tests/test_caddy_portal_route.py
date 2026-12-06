"""The customer portal (/portal/<slug>) must be proxied to the API on the apex and the concierge host.

Found 2026-12-06: the portal shipped but the apex Caddy matcher did not list /portal/*, so every
magic link answered the static site's 404 page.
"""
import pathlib

CADDY = (pathlib.Path(__file__).resolve().parents[2] / "scripts" / "vps" / "Caddyfile").read_text()


def test_portal_is_proxied_on_both_hosts():
    paths = [l for l in CADDY.splitlines() if l.strip().startswith("path ") and "/quote/*" in l]
    assert len(paths) == 2
    assert all("/portal/*" in l for l in paths)
