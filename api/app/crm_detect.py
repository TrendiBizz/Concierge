"""Guess which CRM a business uses, for the owner to confirm. Shared by every connector.

Evidence, strongest first: a connected integration, then scripts/forms embedded on their website
(fetched with the same SSRF-safe fetcher the site tools use), then DNS records of their email/site
domain (looked up over DNS-over-HTTPS), then CRM ids we already hold from imports and the write API.
A guess is only a suggestion: nothing is connected or changed until the owner confirms it.
"""
from __future__ import annotations

import json
import logging
import re
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, integrations, owner_auth, site_tools

log = logging.getLogger("concierge.crm_detect")
router = APIRouter(prefix="/owner/integrations", tags=["crm-detect"])

SITE_SIGNS = {
    "hubspot": (r"js\.hs-scripts\.com", r"js\.hsforms\.net", r"hs-analytics\.net", r"hubspot\.com/", r"hbspt\.forms"),
    "salesforce": (r"servlet\.WebToLead", r"pardot\.com", r"force\.com", r"salesforce\.com", r"pi\.pardot"),
    "pipedrive": (r"webforms\.pipedrive\.com", r"leadbooster", r"pipedrive\.com/"),
    "zoho": (r"zohopublic\.", r"salesiq\.zoho", r"zoho\.com/crm", r"zohocrm", r"zohostatic\.com"),
    "jobber": (r"getjobber\.com", r"clienthub\.getjobber", r"work_request"),
    "servicem8": (r"servicem8\.com",),
    "xero": (r"xero\.com/",),
}
DNS_SIGNS = {
    "hubspot": ("hubspotemail.net", "hubspot.com", "hs-sites"),
    "salesforce": ("salesforce.com", "pardot.com", "exacttarget"),
    "pipedrive": ("pipedrive",),
    "zoho": ("zoho.com", "zoho.eu", "zohomail", "zoho.com.au"),
    "jobber": ("getjobber",),
    "servicem8": ("servicem8",),
    "xero": ("xero.com",),
}
FREE_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com",
             "me.com", "proton.me", "protonmail.com", "xtra.co.nz", "hotmail.co.nz", "yahoo.co.nz"}
HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
DOH = "https://cloudflare-dns.com/dns-query"
QUERIES = (("TXT", ""), ("MX", ""), ("CNAME", "hs1._domainkey."), ("CNAME", "hs2._domainkey."))


async def fetch_site(url: str) -> str:
    """Seam for tests: the homepage HTML, SSRF-safe."""
    got = await site_tools.fetch_text(url, accept="text/html", ua=site_tools.SITE_UA,
                                      timeout=site_tools.SITE_TIMEOUT, max_bytes=site_tools.SITE_MAX_BYTES)
    return got.text if got.status < 400 else ""


async def dns_records(name: str, rtype: str) -> list[str]:
    """Seam for tests: record data as strings, [] when none or on any error."""
    try:
        r = await integrations.http("GET", f"{DOH}?name={name}&type={rtype}", headers={"Accept": "application/dns-json"})
        if r.status_code != 200:
            return []
        return [str(a.get("data", "")).lower() for a in (r.json().get("Answer") or [])]
    except Exception:
        return []


def domains_for(email: str, site_url: str) -> list[str]:
    out: list[str] = []
    mail = (email or "").rpartition("@")[2].strip().lower()
    if mail and mail not in FREE_MAIL and HOST_RE.match(mail):
        out.append(mail)
    host = (urlsplit(site_url if "//" in (site_url or "") else "//" + (site_url or "")).hostname or "").lower().removeprefix("www.")
    if host and HOST_RE.match(host) and host not in out:
        out.append(host)
    return out


async def detect(tenant_id, owner_email: str = "") -> dict:
    tenant = await db.pool().fetchrow("SELECT site_url FROM tenants WHERE id=$1", tenant_id)
    site_url = (tenant["site_url"] if tenant else "") or ""
    score: dict[str, int] = {}
    why: dict[str, list[str]] = {}

    def hit(crm: str, pts: int, reason: str) -> None:
        score[crm] = score.get(crm, 0) + pts
        why.setdefault(crm, []).append(reason)

    for r in await db.pool().fetch(
            "SELECT provider FROM tenant_integrations WHERE tenant_id=$1 AND status='connected'", tenant_id):
        hit(r["provider"], 10, "already connected")
    for r in await db.pool().fetch(
            "SELECT DISTINCT provider FROM integration_links WHERE tenant_id=$1 AND kind='contact'", tenant_id):
        hit(r["provider"], 2, "contacts imported from or pushed by it")
    doms = domains_for(owner_email, site_url)
    if site_url:
        try:
            html = await fetch_site(site_url if site_url.startswith("http") else "https://" + site_url)
            for crm, pats in SITE_SIGNS.items():
                for pat in pats:
                    if re.search(pat, html, re.I):
                        hit(crm, 3, f"website embeds {pat.replace(chr(92), '')}")
                        break
        except Exception as exc:  # noqa: BLE001
            log.info("crm detect: site fetch skipped (%s)", type(exc).__name__)
    for d in doms:
        for rtype, prefix in QUERIES:
            for data in await dns_records(prefix + d, rtype):
                for crm, needles in DNS_SIGNS.items():
                    if any(n in data for n in needles):
                        hit(crm, 2, f"{rtype} record of {d} mentions {crm}")
    ranked = sorted(score, key=lambda c: -score[c])
    levels = {c: v["level"] for c, v in integrations.CRM_SUPPORT.items()}
    return {"suggestion": ranked[0] if ranked else None,
            "candidates": [{"crm": c, "score": score[c], "evidence": why[c][:4], "level": levels.get(c, "bridge")}
                           for c in ranked],
            "checked": {"domains": doms, "website": bool(site_url)},
            "note": "A guess from public signals. Confirm it, or choose another; nothing is connected until you do."}


class ConfirmIn(BaseModel):
    crm: str = Field(pattern=r"^[a-z0-9_-]{1,30}$")


@router.get("/crm-detect")
async def crm_detect(user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    return await detect(user["tenant_id"], user.get("email", ""))


@router.post("/crm-detect/confirm")
async def crm_confirm(body: ConfirmIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    if body.crm not in integrations.CRM_SUPPORT:
        raise HTTPException(400, "Unknown CRM")
    # Stored as a hint row: status 'hint' is never dispatched to, so it cannot send anything.
    await db.pool().execute(
        """INSERT INTO tenant_integrations (tenant_id, provider, status, settings)
           VALUES ($1,'crm_hint','hint',$2::jsonb)
           ON CONFLICT (tenant_id, provider) DO UPDATE SET settings=$2::jsonb""",
        user["tenant_id"], json.dumps({"crm": body.crm}))
    info = integrations.CRM_SUPPORT[body.crm]
    native = body.crm in integrations.PROVIDERS
    return {"crm": body.crm, "level": info["level"], "connect": f"/owner/integrations/{body.crm}/connect" if native else None,
            "enabled": bool(native and integrations.available()[body.crm]["enabled"])}
