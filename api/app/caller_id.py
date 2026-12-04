"""One reader for caller ID, used by every call path (Twilio, Asterisk bridge, voicemail spool).

A carrier sends a real number, a national form (0215551234), or a stand-in for "withheld". Twilio's stand-ins
look like real E.164 numbers (+266696687 is "anonymous"), so a plain "+digits" check invents a caller.
clean() returns an E.164 number when it can, the plain digits when the business's country is unknown, and
"" for anything withheld or unreadable. "" is a real answer: the call is still logged, with no number.
"""
import re

from .contact import normalize_phone

# Twilio documents these as the From value when the caller hides or the network cannot supply a number.
PLACEHOLDER_DIGITS = {"266696687", "86282452253525", "7378742833", "2562533", "8656696", "464"}


def clean(raw: str | None, default_cc: str = "") -> str:
    text = re.sub(r"[\s\-().]", "", (raw or "").strip().strip("<>"))
    if not text or re.search(r"[A-Za-z]", text):          # anonymous, private, unknown, restricted, s
        return ""
    digits = text.lstrip("+")
    if not digits.isdigit() or digits in PLACEHOLDER_DIGITS or len(set(digits)) == 1:
        return ""
    number = normalize_phone(text, default_cc) if text.startswith("+") or default_cc else None
    if not number and not text.startswith("+") and default_cc:
        number = normalize_phone("+" + digits, "")         # a carrier that sent country code without '+'
    if number:
        return number
    if text.startswith("+"):
        return ""
    if 6 <= len(digits) <= 15:                             # country unknown: keep the real digits, invent nothing
        return digits if digits.startswith("0") else "+" + digits if len(digits) >= 8 else digits
    return ""
