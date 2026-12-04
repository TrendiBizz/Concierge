"""Read a business's opening hours from its own public website.

The Bookings screen used to open on Mon-Fri 09:00-17:00 for every customer and ask them to tick
the right days. That is the customer doing data entry we can do ourselves. This module reads the
two places a small business actually publishes hours:

* schema.org JSON-LD (``openingHoursSpecification`` / ``openingHours``) — exact when present;
* a conservative text match ("Mon-Fri 7am-5pm", "Monday to Friday: 7:00am - 5:00pm").

It is deliberately conservative: a wrong opening time silently loses bookings, so anything that
is not unambiguous is left out and the UI falls back to asking. No LLM, no network — the caller
fetches the page.
"""
from __future__ import annotations

import json
import re

_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY_WORDS = {
    "monday": "mon", "mon": "mon", "mo": "mon",
    "tuesday": "tue", "tues": "tue", "tue": "tue", "tu": "tue",
    "wednesday": "wed", "weds": "wed", "wed": "wed", "we": "wed",
    "thursday": "thu", "thurs": "thu", "thur": "thu", "thu": "thu", "th": "thu",
    "friday": "fri", "fri": "fri", "fr": "fri",
    "saturday": "sat", "sat": "sat", "sa": "sat",
    "sunday": "sun", "sun": "sun", "su": "sun",
}
_DAY_RE = "(?:" + "|".join(sorted(_DAY_WORDS, key=len, reverse=True)) + ")"
_TIME = r"\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?"
_RANGE = re.compile(rf"({_TIME})\s*(?:-|–|—|to)\s*({_TIME})", re.I)


def _to_hhmm(value) -> str | None:
    """``7``/``7.30am``/``07:00``/``5pm`` -> ``"HH:MM"``; anything else -> None."""
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"\s*(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?\s*", value, re.I)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = (match.group(3) or "").lower()
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem == "pm" else 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def _day_key(value) -> str | None:
    text = str(value or "").strip().lower()
    text = text.rsplit("/", 1)[-1]          # https://schema.org/Monday
    return _DAY_WORDS.get(text)


def _expand_day_spec(spec: str) -> list[str]:
    """``"Mo-Fr"``, ``"Mon,Wed,Fri"``, ``"Monday to Friday"`` -> day keys in week order."""
    text = spec.lower().replace("–", "-").replace("—", "-")
    found: set[str] = set()
    for part in re.split(r"\s*(?:,|&|and)\s*", text):
        bounds = re.split(r"\s*(?:-|to)\s*", part.strip())
        keys = [k for k in (_day_key(b) for b in bounds) if k]
        if len(keys) == 2 and _DAYS.index(keys[0]) <= _DAYS.index(keys[1]):
            found.update(_DAYS[_DAYS.index(keys[0]):_DAYS.index(keys[1]) + 1])
        else:
            found.update(keys)
    return [day for day in _DAYS if day in found]


def _add(hours: dict[str, list[list[str]]], days, opens, closes) -> None:
    start, end = _to_hhmm(opens), _to_hhmm(closes)
    if not start or not end or start >= end:
        return
    for day in days:
        window = [start, end]
        if window not in hours.setdefault(day, []):
            hours[day].append(window)


def _json_ld_hours(html: str) -> dict[str, list[list[str]]]:
    hours: dict[str, list[list[str]]] = {}
    for raw in re.findall(
            r'<script[^>]+type\s*=\s*["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html, re.I | re.S):
        try:
            payload = json.loads(raw)
        except (ValueError, TypeError):
            continue
        for block in _blocks(payload):
            specs = block.get("openingHoursSpecification")
            for spec in specs if isinstance(specs, list) else [specs]:
                if not isinstance(spec, dict):
                    continue
                raw_days = spec.get("dayOfWeek")
                days = [_day_key(d) for d in (raw_days if isinstance(raw_days, list) else [raw_days])]
                _add(hours, [d for d in days if d], spec.get("opens"), spec.get("closes"))
            raw = block.get("openingHours")
            for line in raw if isinstance(raw, list) else [raw]:
                _text_line(hours, line)
    return hours


def _blocks(payload):
    pending = [payload]
    while pending:
        item = pending.pop()
        if isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, dict):
            if isinstance(item.get("@graph"), list):
                pending.extend(item["@graph"])
            yield item


def _text_line(hours: dict, line) -> bool:
    """One ``Mo-Fr 07:00-17:00`` line -> hours. Returns whether it matched."""
    if not isinstance(line, str):
        return False
    match = re.match(rf"^\s*({_DAY_RE}(?:\s*(?:,|-|–|to|&|and)\s*{_DAY_RE})*)\s*:?\s*({_TIME})\s*(?:-|–|to)\s*({_TIME})\s*$",
                     line, re.I)
    if not match:
        return False
    days = _expand_day_spec(match.group(1))
    if not days:
        return False
    _add(hours, days, match.group(2), match.group(3))
    return True


def _visible_text(html: str) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def _text_hours(html: str) -> dict[str, list[list[str]]]:
    hours: dict[str, list[list[str]]] = {}
    text = _visible_text(html)[:20000]
    # "Mon-Fri 7am-5pm", "Monday to Friday: 7:00am - 5:00pm"
    for match in re.finditer(
            rf"\b({_DAY_RE}(?:\s*(?:,|-|–|to|&|and)\s*{_DAY_RE})*)\s*:?\s*({_TIME})\s*(?:-|–|to)\s*({_TIME})",
            text, re.I):
        days = _expand_day_spec(match.group(1))
        if days:
            _add(hours, days, match.group(2), match.group(3))
    return hours


def extract(html: str) -> dict[str, list[list[str]]]:
    """Opening hours by day (``{"mon": [["07:00","17:00"]]}``); empty when not clear."""
    hours = _json_ld_hours(html)
    if hours:
        return hours
    return _text_hours(html)
