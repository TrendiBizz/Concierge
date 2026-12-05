#!/usr/bin/env python3
"""Tests for the promise-wording rule in page_gate.py.

page_gate.py is a linear script (it parses argv at import), so the rule is
extracted by source markers rather than imported.

The rule must fire on a real promise and stay quiet on an honest negation,
including negations that are not immediately adjacent ("Nobody can guarantee").

Run: python3 scripts/seo/test_page_gate.py
"""
import re
import sys
from pathlib import Path

GATE = Path(__file__).with_name("page_gate.py")
src = GATE.read_text(encoding="utf-8")

start = src.index("NEGATION = re.compile")
end = src.index("for pat in (")
ns: dict = {"re": re}
exec(src[start:end], ns)
guarantee_hits = ns["guarantee_hits"]

CASES = [
    ("We guarantee a ranking or a mention.", True),
    ("We guarantee you will be #1 in a month.", True),
    ("No one can guarantee a ranking or a mention.", False),
    ("Nobody can guarantee a mention in ChatGPT.", False),
    ("Nobody can guarantee a mention. We guarantee results.", True),
    ("It is not possible to guarantee a position.", False),
    ("We never guarantee a position.", False),
    ("You cannot guarantee a ranking, and none of us can.", False),
    ("Guaranteed results.", True),
    ("No test can prove a system is unbreakable, and we will not say otherwise.", False),
    ("we work inside the lines, and no one should guarantee an outcome.", False),
]

failures = 0
for text, should_flag in CASES:
    got = bool(guarantee_hits(text))
    ok = got == should_flag
    failures += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  flag={got!s:<5} expect={should_flag!s:<5} {text[:64]!r}")

print(f"\n{len(CASES) - failures}/{len(CASES)} passed")
sys.exit(1 if failures else 0)
