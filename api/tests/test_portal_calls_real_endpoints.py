"""Every API path the Studio portal calls must actually exist.

Designs.tsx called `/owner/crm/leads` for the customer picker. There is no such route — the list
lives on `/owner/crm` — so the picker silently rendered an empty list and a measured model could
never be turned into a quotation. Nothing failed: the catch block swallowed the 404 and showed
"No enquiries yet". This test reads the portal source and checks each literal path against the
API's own route table, so a typo'd or invented endpoint fails in CI instead of in front of the
customer.
"""

import pathlib
import re

from app.main import app

PORTAL = pathlib.Path(__file__).resolve().parents[2] / "web" / "portal" / "src"

CALL = re.compile(r"""\bapi\(\s*['"]([^'"`]+)['"](?:\s*,\s*['"]([A-Za-z]+)['"])?""")


def portal_calls() -> dict[tuple[str, str], bool]:
    """Literal (method, path) calls used by the portal, mapped to whether the path is a prefix.

    `api('/owner/media/' + kind)` ends in a slash: only its prefix is literal, so any real route
    below it satisfies it. `api('/owner/crm/leads')` is a complete path and must exist exactly.
    The method travels with the path because a route can exist under another verb: the old hub
    PUT `/owner/onboarding` passed a path-only guard but the API only serves GET there.
    """
    found: dict[tuple[str, str], bool] = {}
    for source in PORTAL.glob("*.tsx"):
        for match in CALL.finditer(source.read_text()):
            raw = match.group(1)
            if not raw.startswith("/"):
                continue
            clean = raw.split("?")[0].split("${")[0]
            if not (clean.startswith("/owner") or clean.startswith("/api")):
                continue
            method = (match.group(2) or "").upper()
            if not method:
                # A literal concatenated with a value (`api('/owner/x/' + id, 'POST')`) hides the
                # verb from a call-site regex; bind it to the path prefix instead of guessing GET.
                method = "*" if clean.endswith("/") else "GET"
            found[(method, clean.rstrip("/") or "/")] = clean.endswith("/")
    return found


def api_operations() -> set[tuple[str, str]]:
    operations = set()
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            if method.lower() in {"get", "post", "put", "patch", "delete"}:
                operations.add((method.upper(), path.rstrip("/") or "/"))
    return operations


def test_the_portal_source_was_found():
    assert PORTAL.is_dir(), "portal source moved - this guard would silently pass"
    assert len(portal_calls()) > 10


def test_every_portal_api_call_exists_in_the_api_with_that_method():
    known = api_operations()
    missing = []
    for (method, path), open_ended in sorted(portal_calls().items()):
        if method == "*":
            if any(route == path or (open_ended and route.startswith(path + "/"))
                   for _, route in known):
                continue
            missing.append(f"* {path}")
            continue
        if (method, path) in known:
            continue
        if open_ended and any(
                m == method and route.startswith(path + "/") for m, route in known):
            continue
        missing.append(f"{method} {path}")
    assert not missing, "portal calls endpoints that do not exist:\n  " + "\n  ".join(missing)
