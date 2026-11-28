"""The GEO daily check must notice real page changes, not Cloudflare's per-request noise.

Measured 2026-11-16: `/cdn-cgi/challenge-platform/...ray=<random>` is injected into every HTML
response, so the old `len(text)` fingerprint differed on every fetch. Two consecutive runs
(2026-11-15: 39/39 pages "changed", 2026-11-16: 43/43) reported the whole site as changed and
re-submitted every URL to IndexNow daily — a signal Bing is entitled to read as spam.
"""
import importlib.util
import pathlib

REPO = pathlib.Path(__file__).resolve().parents[2]


def load(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


geo = load("concierge_geo_daily", REPO / "scripts" / "seo" / "geo-daily.py")


def page(*, body: str = "<p>Reception answers 24/7.</p>", modified: str = "2026-11-15") -> str:
    """The page as we deploy it, before Cloudflare touches the response."""
    return (
        '<!doctype html><html><head><script type="application/ld+json">'
        f'{{"@type":"WebPage","dateModified":"{modified}"}}'
        "</script></head><body>"
        f"{body}"
        "</body></html>"
    )


def served(ray: str, *, body: str = "<p>Reception answers 24/7.</p>",
           modified: str = "2026-11-15", csp_nonce: str = "q0ZiStVEcQdM9g==",
           include_challenge: bool = True) -> str:
    """The same page as the browser receives it: content plus Cloudflare's per-request additions."""
    challenge = (
        "<script>!function(){if(document.currentScript)"
        "{(function(){var b=document.createElement('script');"
        "b.nonce='{CSP_NONCE}';b.innerHTML=\"window.__CF$cv$params={r:'" + ray + "',t:'x'}\";"
        "document.head.appendChild(b);var u='/cdn-cgi/challenge-platform/scripts/jsd/main.js"
        "?ray=" + ray + "',a=document.createElement('script');a.src=u;"
        "document.head.appendChild(a)})();}}();</script>"
    )
    # Cloudflare Web Analytics beacon plus a CSP-styled element, each stamped with a fresh
    # per-request nonce (seen live from 2026-11-21).
    beacon = (
        '<script type="module" src="https://static.cloudflareinsights.com/beacon.min.js/vce70182"'
        ' integrity="sha512-UKNk8GbxkABx" nonce="' + csp_nonce + '"'
        ' data-cf-beacon=\'{"version":"2024","rayId":"' + ray + '"}\'></script>'
        f'<style nonce="{csp_nonce}">body{{color:#111}}</style>'
    )
    base = page(body=body, modified=modified).removesuffix("</body></html>")
    return base + (challenge if include_challenge else "") + beacon + "</body></html>"



def test_fingerprint_ignores_the_cloudflare_analytics_nonce():
    """Cloudflare stamps a new CSP nonce on its beacon and styles on every request. Hashing it
    made all 44 pages look changed on 2026-11-21 and 2026-11-22 and re-pinged IndexNow daily."""
    first = geo.fingerprint(served("a5b02818dae9d993", csp_nonce="q0ZiStVEcQdM9g=="))
    second = geo.fingerprint(served("a5b02818dae9d993", csp_nonce="B+DhXGOJbgOcsj+F4dcgVw=="))
    assert first == second


def test_fingerprint_ignores_a_fresh_ray_and_nonce_together():
    a = geo.fingerprint(served("a5b02818dae9d993", csp_nonce="aaa111=="))
    b = geo.fingerprint(served("a5b0281b28cd1c5c", csp_nonce="bbb222=="))
    assert a == b


def test_csp_nonce_stripping_keeps_a_real_style_change_visible():
    a = geo.fingerprint(served("a5b02818dae9d993", body="<p>Reception answers 24/7.</p>"))
    b = geo.fingerprint(served("a5b02818dae9d993", body="<p>Reception answers 24/7, holidays too.</p>"))
    assert a != b



def test_fingerprint_ignores_the_cloudflare_challenge_script():
    """Cloudflare injects the challenge script only on *some* responses, so the same page can
    arrive with or without it, and with a different ray token each time."""
    clean = served("a5b02818dae9d993", include_challenge=False)
    assert "<script>!function()" not in clean
    assert geo.fingerprint(clean) == geo.fingerprint(served("a5b02818dae9d993"))
    assert geo.fingerprint(clean) == geo.fingerprint(served("a5b0281b28cd1c5c"))


def test_fingerprint_notices_a_real_content_change():
    before = geo.fingerprint(served("a5b02818dae9d993"))
    after = geo.fingerprint(
        served("a5b02818dae9d993", body="<p>Reception answers 24/7, including holidays.</p>"))
    assert before != after, "edited page content must still count as changed"


def test_fingerprint_notices_a_new_date_modified():
    old = geo.fingerprint(served("a5b02818dae9d993", modified="2026-11-01"))
    new = geo.fingerprint(served("a5b02818dae9d993", modified="2026-11-16"))
    assert old != new
    assert new.endswith(":2026-11-16"), "the page's own dateModified must be carried in the state"


def test_second_run_on_the_same_day_does_not_overwrite_the_first_report(tmp_path, monkeypatch):
    """A same-day re-run reports "0 changed" — it must not erase the day's real delta."""
    monkeypatch.setattr(geo, "OUT", tmp_path)
    first = geo.report_path("2026-11-24")
    assert first == tmp_path / "2026-11-24.md"
    first.write_text("# GEO daily check — 2026-11-24\n\n- changed since last run: 44\n")
    second = geo.report_path("2026-11-24")
    assert second == tmp_path / "2026-11-24-2.md", "a re-run must get its own file"
    second.write_text("# GEO daily check — 2026-11-24\n\n- changed since last run: 0\n")
    assert geo.report_path("2026-11-24") == tmp_path / "2026-11-24-3.md"
    assert "44" in first.read_text(), "the first run's report is the day's evidence and must survive"


def test_network_failure_writes_a_failed_report_instead_of_dying_silently(tmp_path, monkeypatch, capsys):
    """2026-11-25 → 2026-11-27: DNS was down, `main()` died on the first fetch and wrote nothing.

    No report, no state change, no trace: a broken day was indistinguishable from a day the
    check never ran. The run must now leave a FAILED record and exit non-zero.
    """
    import urllib.error

    monkeypatch.setattr(geo, "OUT", tmp_path)
    monkeypatch.setattr(geo, "STATE", tmp_path / ".geo-state.json")

    def dead_network(*args, **kwargs):
        raise urllib.error.URLError(OSError(8, "nodename nor servname provided, or not known"))

    monkeypatch.setattr(geo, "get", dead_network)

    assert geo.main() == 1, "a run that measured nothing must not report success"

    reports = sorted(tmp_path.glob("*.md"))
    assert len(reports) == 1, "the failed run must still write exactly one record"
    text = reports[0].read_text()
    assert "FAILED" in text
    assert "nodename nor servname provided" in text, "the cause must be in the record"
    assert "not evidence that the site is healthy" in text
    assert "script exit code: 1" in text
    assert not (tmp_path / ".geo-state.json").exists(), "a failed run must not save page state"


def test_a_successful_run_exits_zero_and_writes_no_failed_report(tmp_path, monkeypatch):
    """The failure path must not hijack the normal one."""
    monkeypatch.setattr(geo, "OUT", tmp_path)
    monkeypatch.setattr(geo, "STATE", tmp_path / ".geo-state.json")
    monkeypatch.setattr(geo, "get", lambda *a, **k: (404, b""))
    monkeypatch.setattr(geo, "bing_visibility", lambda *a, **k: (False, None))

    assert geo.main() == 0
    reports = sorted(tmp_path.glob("*.md"))
    assert len(reports) == 1
    text = reports[0].read_text()
    assert "FAILED" not in text
    assert "sitemap: HTTP 404" in text
