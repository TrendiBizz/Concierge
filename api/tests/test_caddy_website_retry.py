"""Deploys restart the website container. The gateway must retry it instead of returning 502 to crawlers
(Bing logged 5xx on 2026-12-30; a probe reproduced one 502 during a deploy restart on 2026-12-31)."""
import re
from pathlib import Path

CADDY = Path(__file__).resolve().parents[2] / "scripts" / "vps" / "Caddyfile"


def test_website_proxy_retries_during_restart():
    text = CADDY.read_text(encoding="utf-8")
    blocks = re.findall(r"reverse_proxy website:8080\s*\{([^}]*)\}", text)
    assert blocks, "website reverse_proxy has no retry block"
    for b in blocks:
        assert "lb_try_duration" in b
    assert not re.search(r"reverse_proxy website:8080\s*\n", text), "a website route without retry remains"
