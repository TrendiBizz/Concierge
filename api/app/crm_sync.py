"""Shared plumbing for native CRM connectors (HubSpot first; Pipedrive, Zoho, Salesforce, Jobber reuse it).

A vendor module supplies an adapter object with:
  provider            "hubspot"
  default_map         {our field: the CRM's property name}
  async push(tenant_id, event, payload)        our event -> CRM records
  async list_changed(tenant_id, since_ms)      CRM contacts changed since a time -> [normalised dicts]

Rules kept here, once:
  * two-way sync is last-write-wins on the contact's modified time;
  * loop guard: a short hash of the fields last synced is stored per contact (integration_links kind
    "hash"). A record whose hash is unchanged is skipped in both directions, so our own push never
    comes back as a "CRM change" and a pulled change never gets pushed straight back;
  * the per-tenant field mapping is stored in tenant_integrations.settings and owner-editable.
"""
from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import logging
import re
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, owner_auth
from .config import get_settings

log = logging.getLogger("concierge.crm_sync")
router = APIRouter(prefix="/owner/integrations", tags=["crm-sync"])

OUR_FIELDS = ("email", "phone", "company", "first_name", "last_name")
PROP_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,99}$")   # Zoho/Salesforce field names are mixed case (Last_Name, Foo__c)
PULL_PAGES_PER_TICK = 5
ADAPTERS: dict[str, object] = {}
_CONTACT_LOCKS: dict[tuple[str, str], asyncio.Lock] = {}


def contact_lock(tenant_id, provider: str) -> asyncio.Lock:
    """customer.created and customer.enquiry fire back to back for one person; without this both
    search, find nothing, and create the contact twice in the CRM."""
    return _CONTACT_LOCKS.setdefault((str(tenant_id), provider), asyncio.Lock())


def register(adapter) -> None:
    ADAPTERS[adapter.provider] = adapter


# ---- identity helpers ------------------------------------------------------------------------
def split_name(full: str) -> tuple[str, str]:
    parts = (full or "").strip().split()
    if not parts:
        return "", ""
    return parts[0][:100], " ".join(parts[1:])[:100]


def fields_hash(email: str, phone: str, company: str, first: str, last: str) -> str:
    norm = "|".join((v or "").strip().lower() for v in (email, phone, company, first, last))
    return hashlib.sha256(norm.encode()).hexdigest()[:20]


async def link_get(tenant_id, provider, kind, local_key):
    return await db.pool().fetchval(
        "SELECT external_id FROM integration_links WHERE tenant_id=$1 AND provider=$2 AND kind=$3 AND local_key=$4",
        tenant_id, provider, kind, local_key)


async def link_put(tenant_id, provider, kind, local_key, external_id) -> None:
    await db.pool().execute(
        "INSERT INTO integration_links (tenant_id,provider,kind,local_key,external_id) VALUES ($1,$2,$3,$4,$5) "
        "ON CONFLICT (tenant_id,provider,kind,local_key) DO UPDATE SET external_id=EXCLUDED.external_id",
        tenant_id, provider, kind, local_key, external_id)


async def case_by_external(tenant_id, provider, external_id):
    key = await db.pool().fetchval(
        "SELECT local_key FROM integration_links WHERE tenant_id=$1 AND provider=$2 AND kind='contact' AND external_id=$3",
        tenant_id, provider, external_id)
    if not key:
        return None
    return await db.pool().fetchrow(
        "SELECT * FROM customer_cases WHERE tenant_id=$1 AND case_key=$2", tenant_id, key)


async def case_for_event(tenant_id, *, case_key="", phone="", email=""):
    """The local customer an event is about: by case key, else by the phone/email we hold for them."""
    if case_key:
        row = await db.pool().fetchrow(
            "SELECT * FROM customer_cases WHERE tenant_id=$1 AND case_key=$2", tenant_id, case_key)
        if row:
            return row
    if email:
        row = await db.pool().fetchrow(
            "SELECT * FROM customer_cases WHERE tenant_id=$1 AND lower(primary_email)=lower($2) LIMIT 1", tenant_id, email)
        if row:
            return row
    if phone:
        return await db.pool().fetchrow(
            "SELECT * FROM customer_cases WHERE tenant_id=$1 AND primary_phone=$2 LIMIT 1", tenant_id, phone)
    return None


# ---- settings: field mapping + pull cursor ---------------------------------------------------
async def _settings(tenant_id, provider) -> dict:
    raw = await db.pool().fetchval(
        "SELECT settings FROM tenant_integrations WHERE tenant_id=$1 AND provider=$2", tenant_id, provider)
    if isinstance(raw, str):
        raw = json.loads(raw)
    return dict(raw or {})


async def _save_settings(tenant_id, provider, **changes) -> None:
    cur = await _settings(tenant_id, provider)
    cur.update(changes)
    await db.pool().execute(
        "UPDATE tenant_integrations SET settings=$3::jsonb WHERE tenant_id=$1 AND provider=$2",
        tenant_id, provider, json.dumps(cur))


async def get_mapping(tenant_id, provider) -> dict:
    default = dict(ADAPTERS[provider].default_map)
    override = (await _settings(tenant_id, provider)).get("mapping") or {}
    return {**default, **{k: v for k, v in override.items() if k in OUR_FIELDS and PROP_RE.match(str(v))}}


class MappingIn(BaseModel):
    mapping: dict[str, str] = Field(max_length=len(OUR_FIELDS))


@router.get("/{provider}/mapping")
async def read_mapping(provider: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    if provider not in ADAPTERS:
        raise HTTPException(404, "No field mapping for that integration")
    return {"provider": provider, "default": ADAPTERS[provider].default_map,
            "mapping": await get_mapping(user["tenant_id"], provider), "our_fields": list(OUR_FIELDS)}


@router.put("/{provider}/mapping")
async def write_mapping(provider: str, body: MappingIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    if provider not in ADAPTERS:
        raise HTTPException(404, "No field mapping for that integration")
    bad = [k for k in body.mapping if k not in OUR_FIELDS]
    if bad:
        raise HTTPException(400, f"Unknown field(s): {', '.join(bad)}. Allowed: {', '.join(OUR_FIELDS)}")
    for k, v in body.mapping.items():
        if not PROP_RE.match(v):
            raise HTTPException(400, f"Property name for {k} must be letters, digits and underscores")
    if not await db.pool().fetchval(
            "SELECT 1 FROM tenant_integrations WHERE tenant_id=$1 AND provider=$2 AND status='connected'",
            user["tenant_id"], provider):
        raise HTTPException(409, "Connect it first")
    await _save_settings(user["tenant_id"], provider, mapping=body.mapping)
    return {"mapping": await get_mapping(user["tenant_id"], provider)}


@router.post("/{provider}/sync-now")
async def sync_now(provider: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    if provider not in ADAPTERS:
        raise HTTPException(404, "No two-way sync for that integration")
    if not await db.pool().fetchval(
            "SELECT 1 FROM tenant_integrations WHERE tenant_id=$1 AND provider=$2 AND status='connected'",
            user["tenant_id"], provider):
        raise HTTPException(409, "Connect it first")
    return await pull_tenant(user["tenant_id"], provider)


# ---- pull: CRM -> our contacts ---------------------------------------------------------------
# Tasks created during reconciliation inherit this context. Other providers
# and webhook subscribers still receive the new customer event.
IMPORT_ORIGIN = contextvars.ContextVar("crm_import_origin", default=None)


async def apply_remote_contact(tenant_id, provider: str, rec: dict) -> str:
    origin = IMPORT_ORIGIN.set((tenant_id, provider))
    try:
        return await _apply_remote_contact(tenant_id, provider, rec)
    finally:
        IMPORT_ORIGIN.reset(origin)


async def _apply_remote_contact(tenant_id, provider: str, rec: dict) -> str:
    """Apply one normalised CRM contact: rec has external_id, email, phone, company, first_name,
    last_name, modified_ms. Returns created / updated / skipped / ignored."""
    from . import casetimeline
    h = fields_hash(rec.get("email", ""), rec.get("phone", ""), rec.get("company", ""),
                    rec.get("first_name", ""), rec.get("last_name", ""))
    case = await case_by_external(tenant_id, provider, rec["external_id"])
    if case:
        if await link_get(tenant_id, provider, "hash", case["case_key"]) == h:
            return "skipped"        # our own push echoing back, or nothing changed
        if await is_sot(tenant_id, provider):
            await write_authoritative(tenant_id, provider, case, rec, h)   # CRM wins, no time compare
            return "updated"
        mod_ms = int(rec.get("modified_ms") or 0)
        if mod_ms and mod_ms < int(case["updated_at"].timestamp() * 1000):
            return "skipped"        # last write wins: our copy is newer, our next push carries it
        name = f"{rec.get('first_name', '')} {rec.get('last_name', '')}".strip()
        await db.pool().execute(
            "UPDATE customer_cases SET display_name=COALESCE(NULLIF($3,''),display_name), "
            "company=COALESCE(NULLIF($4,''),company), updated_at=now() WHERE tenant_id=$1 AND case_key=$2",
            tenant_id, case["case_key"], name, rec.get("company", ""))
        await _reconcile(tenant_id, rec, casetimeline)
        await link_put(tenant_id, provider, "hash", case["case_key"], h)
        return "updated"
    if not (rec.get("email") or rec.get("phone")):
        return "ignored"            # we identify customers by phone or email
    created = await _reconcile(tenant_id, rec, casetimeline)
    if not created:
        return "ignored"
    await link_put(tenant_id, provider, "contact", created["case_key"], rec["external_id"])
    await link_put(tenant_id, provider, "hash", created["case_key"], h)
    return "created"


async def _reconcile(tenant_id, rec, casetimeline):
    tenant = await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", tenant_id)
    cc = casetimeline.tenant_country_code(dict(tenant) if tenant else None)
    name = f"{rec.get('first_name', '')} {rec.get('last_name', '')}".strip() or rec.get("company", "")
    try:
        return await casetimeline.reconcile(
            tenant_id, phone=rec.get("phone", ""), email=rec.get("email", ""), name=name,
            company=rec.get("company", ""), default_cc=cc, source="crm")
    except Exception:
        return None


async def pull_tenant(tenant_id, provider: str) -> dict:
    adapter = ADAPTERS[provider]
    cursor = int((await _settings(tenant_id, provider)).get("pull_cursor") or 0)
    counts = {"created": 0, "updated": 0, "skipped": 0, "ignored": 0}
    try:
        for _ in range(PULL_PAGES_PER_TICK):
            batch = await adapter.list_changed(tenant_id, cursor)
            if not batch:
                break
            for rec in batch:
                counts[await apply_remote_contact(tenant_id, provider, rec)] += 1
            top = max(int(r.get("modified_ms") or 0) for r in batch)
            if top <= cursor and len(batch) < 100:
                break
            cursor = max(cursor, top)
            await _save_settings(tenant_id, provider, pull_cursor=cursor)
            if len(batch) < 100:
                break
        await db.pool().execute(
            "UPDATE tenant_integrations SET last_sync_at=now(), last_error='' WHERE tenant_id=$1 AND provider=$2",
            tenant_id, provider)
    except Exception as exc:  # noqa: BLE001
        log.warning("pull %s failed: %s", provider, type(exc).__name__)
        await db.pool().execute("UPDATE tenant_integrations SET last_error=$3 WHERE tenant_id=$1 AND provider=$2",
                                tenant_id, provider, f"pull failed: {exc}"[:200])
        counts["error"] = type(exc).__name__
    return counts


async def pull_all() -> None:
    for provider in ADAPTERS:
        rows = await db.pool().fetch(
            "SELECT tenant_id FROM tenant_integrations WHERE licence_access(tenant_id,'crm') AND provider=$1 AND status='connected'", provider)
        for r in rows:
            await pull_tenant(r["tenant_id"], provider)
    try:
        from . import accounting
        await accounting.sync_payments_all()
    except Exception:  # noqa: BLE001
        log.warning("accounting payment sweep will retry")


async def run_forever(stop: asyncio.Event, interval_seconds: int = 300) -> None:
    while not stop.is_set():
        try:
            await pull_all()
        except Exception:
            log.warning("CRM pull sweep will retry")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass


# ---- Phase 2: CRM as source of truth (docs/CRM_PHASE2_DESIGN.md) -----------------------------
# Opt-in per tenant+provider (settings.source_of_truth). For the five mapped fields the CRM wins;
# our copy is a cache. Reads are bounded: time budget, 60 s TTL, per-tenant circuit breaker, and on
# any failure the cache is used and the call goes on. Do-not-contact (suppressions) is ours and is
# never touched here: either side saying stop is honoured.
SOT_PROVIDERS = ("hubspot", "pipedrive", "zoho", "salesforce")   # Jobber excluded (design decision C)
SOT_TTL_S, BREAKER_FAILS, BREAKER_WINDOW_S, BREAKER_OPEN_S = 60, 3, 60, 300
BUDGET_VOICE_S, BUDGET_DEFAULT_S = 0.8, 2.0
_IN_SOT: contextvars.ContextVar[bool] = contextvars.ContextVar("crm_sot_active", default=False)
_SOT_CACHE: dict[tuple, tuple[float, object]] = {}
_BREAKER: dict[tuple[str, str], dict] = {}
_OPTIN: dict[str, tuple[float, str | None]] = {}


class CrmGone(Exception):
    """The linked CRM record no longer exists (deleted or merged away)."""


def reset_sot_state() -> None:
    _SOT_CACHE.clear(); _BREAKER.clear(); _OPTIN.clear()


async def sot_provider(tenant_id) -> str | None:
    """The one provider this tenant opted in to, or None. Kill switch: CRM_SOT_ENABLED=false."""
    if not get_settings().crm_sot_enabled:
        return None
    hit = _OPTIN.get(str(tenant_id))
    if hit and hit[0] > time.monotonic():
        return hit[1]
    row = await db.pool().fetchval(
        "SELECT provider FROM tenant_integrations WHERE tenant_id=$1 AND status='connected' "
        "AND settings->>'source_of_truth'='true' AND provider = ANY($2::text[]) LIMIT 1",
        tenant_id, list(SOT_PROVIDERS))
    _OPTIN[str(tenant_id)] = (time.monotonic() + 15, row)
    return row


async def is_sot(tenant_id, provider: str) -> bool:
    return await sot_provider(tenant_id) == provider


def _breaker_open(tenant_id, provider) -> bool:
    b = _BREAKER.get((str(tenant_id), provider))
    return bool(b and b.get("open_until", 0) > time.monotonic())


def _breaker_note(tenant_id, provider, ok: bool) -> None:
    key, now = (str(tenant_id), provider), time.monotonic()
    b = _BREAKER.setdefault(key, {"fails": [], "open_until": 0})
    if ok:
        b["fails"].clear()
        return
    b["fails"] = [t for t in b["fails"] if now - t < BREAKER_WINDOW_S] + [now]
    if len(b["fails"]) >= BREAKER_FAILS:
        b["open_until"], b["fails"] = now + BREAKER_OPEN_S, []


async def _fallback(tenant_id, provider, reason: str) -> None:
    log.warning("crm_read_fallback tenant=%s provider=%s reason=%s", tenant_id, provider, reason)
    await db.pool().execute(
        "UPDATE tenant_integrations SET last_error=$3 WHERE tenant_id=$1 AND provider=$2",
        tenant_id, provider, f"crm_read_fallback: {reason}"[:200])


async def read_through(tenant_id, provider: str, *, email="", phone="", external_id="", budget=BUDGET_DEFAULT_S):
    """CRM contact (normalised dict), None (no match / cache only), or raise CrmGone (orphaned)."""
    key = (str(tenant_id), provider, external_id or email.lower() or phone)
    hit = _SOT_CACHE.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    if _breaker_open(tenant_id, provider):
        return None
    adapter = ADAPTERS[provider]
    try:
        rec = await asyncio.wait_for(
            adapter.get_contact(tenant_id, email=email, phone=phone, external_id=external_id), budget)
    except CrmGone:
        _breaker_note(tenant_id, provider, True)
        raise
    except Exception as exc:  # noqa: BLE001  timeout, 401/403/429/5xx, token refresh failure
        _breaker_note(tenant_id, provider, False)
        await _fallback(tenant_id, provider, type(exc).__name__ + ": " + str(exc)[:80])
        return None
    _breaker_note(tenant_id, provider, True)
    _SOT_CACHE[key] = (time.monotonic() + SOT_TTL_S, rec)
    return rec


async def write_authoritative(tenant_id, provider, case, rec: dict, h: str | None = None) -> None:
    """CRM values replace our five fields on this case. The old phone/email stay as aliases so a
    returning caller is still recognised (decision E). Empty CRM values never blank ours."""
    from . import casetimeline
    tenant = await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", tenant_id)
    cc = casetimeline.tenant_country_code(dict(tenant) if tenant else None)
    name = f"{rec.get('first_name', '')} {rec.get('last_name', '')}".strip()
    email = (rec.get("email") or "").strip().lower()[:200]
    phone = (casetimeline.normalize_phone(rec.get("phone") or "", cc) or "")[:40]
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            if phone and await conn.fetchval(
                    "SELECT 1 FROM customer_addresses WHERE tenant_id=$1 AND kind='phone' AND value=$2 AND case_id<>$3",
                    tenant_id, phone, case["id"]):
                phone = ""          # that number belongs to another customer here: never steal it
            if email and await conn.fetchval(
                    "SELECT 1 FROM customer_addresses WHERE tenant_id=$1 AND kind='email' AND value=$2 AND case_id<>$3",
                    tenant_id, email, case["id"]):
                email = ""
            await conn.execute(
                "UPDATE customer_cases SET display_name=COALESCE(NULLIF($3,''),display_name), "
                "company=COALESCE(NULLIF($4,''),company), primary_email=COALESCE(NULLIF($5,''),primary_email), "
                "primary_phone=COALESCE(NULLIF($6,''),primary_phone), updated_at=now() "
                "WHERE tenant_id=$1 AND id=$2",
                tenant_id, case["id"], name, rec.get("company", ""), email, phone)
            await casetimeline._remember(conn, tenant_id, case["id"], phone=phone, email=email, source="crm")
    await link_put(tenant_id, provider, "contact", case["case_key"], rec["external_id"])
    await link_put(tenant_id, provider, "hash", case["case_key"], h or fields_hash(
        rec.get("email", ""), rec.get("phone", ""), rec.get("company", ""),
        rec.get("first_name", ""), rec.get("last_name", "")))


async def apply_authoritative(tenant_id, provider: str, rec: dict, case=None) -> dict | None:
    """Apply one live CRM read; returns the refreshed case row (what the call/chat/quote uses)."""
    case = case or await case_by_external(tenant_id, provider, rec["external_id"]) or await case_for_event(
        tenant_id, email=rec.get("email", ""), phone=rec.get("phone", ""))
    if not case:
        return None
    await write_authoritative(tenant_id, provider, case, rec)
    return await db.pool().fetchrow("SELECT * FROM customer_cases WHERE id=$1", case["id"])


async def sot_refresh(tenant_id, case: dict | None, *, email="", phone="", source="") -> dict | None:
    """Called after identity resolution. Never raises, never blocks past the budget."""
    if _IN_SOT.get() or not case:
        return case
    try:
        provider = await sot_provider(tenant_id)
        if not provider:
            return case
        em, ph = email or case.get("primary_email") or "", phone or case.get("primary_phone") or ""
        voice = any(w in (source or "") for w in ("voice", "call", "phone"))
        budget = BUDGET_VOICE_S if voice else BUDGET_DEFAULT_S
        ext = await link_get(tenant_id, provider, "contact", case["case_key"]) or ""
        token = _IN_SOT.set(True)
        try:
            try:
                rec = await read_through(tenant_id, provider, email=em, phone=ph, external_id=ext, budget=budget)
            except CrmGone:
                rec = None
                if em or ph:    # merged away: the surviving record is found by email/phone
                    try:
                        rec = await read_through(tenant_id, provider, email=em, phone=ph, budget=budget)
                    except CrmGone:
                        rec = None
                if not rec:
                    await link_put(tenant_id, provider, "orphan", case["case_key"], ext)
                    return case
            if not rec:
                return case
            fresh = await apply_authoritative(tenant_id, provider, rec, case=case)
            return dict(fresh) if fresh else case
        finally:
            _IN_SOT.reset(token)
    except Exception as exc:  # noqa: BLE001
        log.warning("sot_refresh failed: %s", type(exc).__name__)
        return case


class SotIn(BaseModel):
    enabled: bool


@router.put("/{provider}/source-of-truth")
async def set_source_of_truth(provider: str, body: SotIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    if provider not in SOT_PROVIDERS or provider not in ADAPTERS:
        raise HTTPException(404, "That integration cannot be your source of truth")
    tid = user["tenant_id"]
    if not await db.pool().fetchval(
            "SELECT 1 FROM tenant_integrations WHERE tenant_id=$1 AND provider=$2 AND status='connected'", tid, provider):
        raise HTTPException(409, "Connect it first")
    if body.enabled:
        other = await db.pool().fetchval(
            "SELECT provider FROM tenant_integrations WHERE tenant_id=$1 AND provider<>$2 AND status='connected' "
            "AND settings->>'source_of_truth'='true'", tid, provider)
        if other:
            raise HTTPException(409, f"{other} is already your source of truth; turn it off first")
    await _save_settings(tid, provider, source_of_truth=bool(body.enabled))
    _OPTIN.pop(str(tid), None)
    return {"provider": provider, "source_of_truth": bool(body.enabled),
            "note": ("Contact name, email, phone and company are now managed by " + provider
                     + ". Edits to them in Concierge are not sent back.") if body.enabled else
                    "Back to two-way sync. Nothing was deleted."}


@router.get("/{provider}/source-of-truth")
async def get_source_of_truth(provider: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    s = await _settings(user["tenant_id"], provider)
    return {"provider": provider, "source_of_truth": bool(s.get("source_of_truth")),
            "available": provider in SOT_PROVIDERS and get_settings().crm_sot_enabled,
            "last_error": await db.pool().fetchval(
                "SELECT last_error FROM tenant_integrations WHERE tenant_id=$1 AND provider=$2",
                user["tenant_id"], provider) or ""}
