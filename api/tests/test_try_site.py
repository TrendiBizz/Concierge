"""POST /api/try-concierge: answers from the visitor's own site, bounded, and stores nothing."""
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import site_tools, try_site
from app.routers import public

WORDS = "We build decks and fences across the city and quote every job after a site visit. " * 8


def html(body):
    return f"<html><head><title>Acme Decks</title></head><body><main><article>{body}</article></main></body></html>"


@pytest.fixture
def demo(monkeypatch):
    state = SimpleNamespace(prompts=[], fetched=[], pages={
        "https://acme.test/": html(f"<p>{WORDS}</p><a href='/pricing'>Prices</a><a href='https://other.test/pricing'>x</a>"),
        "https://acme.test/pricing": html(f"<p>Decks start at $4,000. {WORDS}</p>")})

    async def fetch(url, **kwargs):
        state.fetched.append(url)
        if url not in state.pages:
            raise httpx.ConnectError("no")
        return site_tools.Fetched(200, url, {"content-type": "text/html"}, state.pages[url])

    async def complete(messages, **kwargs):
        state.prompts.append(messages)
        return SimpleNamespace(content="Decks start at $4,000.")

    monkeypatch.setattr(try_site.site_tools, "fetch_text", fetch)
    monkeypatch.setattr(try_site.llm, "complete", complete)
    monkeypatch.setattr(try_site, "visitor_limiter", try_site.RateLimiter(3, 3600))
    monkeypatch.setattr(try_site, "daily_limiter", try_site.RateLimiter(2, 86400))
    monkeypatch.setattr(try_site, "_cache", {})
    app = FastAPI()
    app.include_router(public.router)
    state.post = lambda **body: TestClient(app).post("/api/try-concierge", json=body)
    return state


def test_it_answers_from_the_same_site_only_and_reuses_the_pages(demo):
    r = demo.post(url="acme.test", question="What does a deck cost?")
    assert r.status_code == 200, r.text
    assert r.json() == {"answer": "Decks start at $4,000.", "pages": ["https://acme.test/", "https://acme.test/pricing"]}
    assert "Decks start at $4,000." in demo.prompts[0][1]["content"]
    assert not any("other.test" in u for u in demo.fetched)
    assert demo.post(url="acme.test", question="Do you do fences?").status_code == 200
    assert len(demo.fetched) == 2


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "localhost", "http://acme.test:8000/", "file:///etc/passwd"])
def test_internal_addresses_are_refused(demo, url):
    assert demo.post(url=url, question="Are you open?").status_code == 400
    assert demo.fetched == [] and demo.prompts == []


def test_a_bad_question_or_dead_site_never_reaches_the_model(demo):
    assert demo.post(url="acme.test", question="").status_code == 400
    assert demo.post(url="acme.test", question="x" * 301).status_code == 400
    assert demo.post(url="gone.test", question="Are you open?").status_code == 502
    assert demo.prompts == []


def test_the_daily_ceiling_and_the_visitor_limit_stop_spend(demo):
    codes = [demo.post(url="acme.test", question="Are you open?").status_code for _ in range(4)]
    assert codes == [200, 200, 503, 429]
    assert len(demo.prompts) == 2


def test_form_placeholders_do_not_use_the_low_contrast_browser_grey():
    """2026-12-23: the default grey measured 3.15:1 on the dark form; the floor is 4.5:1."""
    import pathlib
    import re
    css = (pathlib.Path(__file__).resolve().parents[2] / "website" / "styles.css").read_text()
    rule = re.search(r"input::placeholder,textarea::placeholder \{([^}]*)\}", css)
    assert rule and "color:inherit" in rule[1]
    alpha = float(re.search(r"opacity:([.\d]+)", rule[1])[1])

    def luminance(rgb):
        parts = [v / 3294.6 if v <= 10.31 else ((v / 255 + .055) / 1.055) ** 2.4 for v in rgb]
        return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2]

    text, field = (242, 247, 255), (20, 41, 75)
    shown = [alpha * t + (1 - alpha) * f for t, f in zip(text, field)]
    assert (luminance(shown) + .05) / (luminance(field) + .05) >= 4.5
