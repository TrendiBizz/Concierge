"""The phone pages may only promise what a call really gets.

2026-12-23: they said opening hours, public holidays, voicemail, a nominated number and on-call
escalation all worked. Call routing knows one weekly timetable and every alert is sent the same way.
"""
import html
import json
import pathlib
import re

import pytest

SITE = pathlib.Path(__file__).resolve().parents[2] / "website"
PAGES = ("ai-answering-service", "after-hours-answering", "ai-phone-answering", "ai-office-clinics",
         "ai-office-builders", "ai-receptionist-for-plumbers")
FALSE_CLAIMS = re.compile(
    r"public-holiday behaviour|number you nominate|only inside those windows|nominated on-call|"
    r"urgent calls are escalated|to a person immediately|in the hours you set|many customers use|"
    r"which numbers it can reach", re.I)


def _text(markup):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", markup)).split())


@pytest.mark.parametrize("name", PAGES)
def test_no_phone_behaviour_we_do_not_have(name):
    assert not FALSE_CLAIMS.findall((SITE / f"{name}.html").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", PAGES)
def test_faq_schema_says_what_the_page_says(name):
    page = (SITE / f"{name}.html").read_text(encoding="utf-8")
    graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S).group(1))["@graph"]
    schema = [(_text(q["name"]), _text(q["acceptedAnswer"]["text"]))
              for node in graph if node["@type"] == "FAQPage" for q in node["mainEntity"]]
    shown = {(_text(q), _text(a)) for q, a in re.findall(r"<summary>(.*?)</summary>\s*<p>(.*?)</p>", page, re.S)}
    assert set(schema) <= shown


def test_after_hours_page_states_the_limits():
    page = _text((SITE / "after-hours-answering.html").read_text(encoding="utf-8"))
    assert "does not know your holidays" in page and "Nobody is paged" in page
