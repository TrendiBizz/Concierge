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
import hashlib
import json
import logging
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, owner_auth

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
async def apply_remote_contact(tenant_id, provider: str, rec: dict) -> str:
    """Apply one normalised CRM contact: rec has external_id, email, phone, company, first_name,
    last_name, modified_ms. Returns created / updated / skipped / ignored."""
    from . import casetimeline
    h = fields_hash(rec.get("email", ""), rec.get("phone", ""), rec.get("company", ""),
                    rec.get("first_name", ""), rec.get("last_name", ""))
    case = await case_by_external(tenant_id, provider, rec["external_id"])
    if case:
        if await link_get(tenant_id, provider, "hash", case["case_key"]) == h:
            return "skipped"        # our own push echoing back, or nothing changed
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
            "SELECT tenant_id FROM tenant_integrations WHERE provider=$1 AND status='connected'", provider)
        for r in rows:
            await pull_tenant(r["tenant_id"], provider)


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
