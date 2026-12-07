"""Jobs (work orders) between quote and invoice.

A job holds where and when the work happens, who does it, its status, notes and photos, and links to the
contact, quote, appointment and invoice. Accepting a quote creates its job (once; unique per quote). Marking a
job done does not bill anyone by itself: the response carries `invoice_offer` and the Studio button / endpoint
`POST /owner/jobs/{id}/invoice` issues the invoice (idempotent, one per quote).
"""
from __future__ import annotations

import json
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from . import db, owner_auth, undo

router = APIRouter(prefix="/owner/jobs", tags=["jobs"])
STATUSES = ("scheduled", "in_progress", "done", "cancelled")
MOVES = {"scheduled": ("in_progress", "done", "cancelled"), "in_progress": ("scheduled", "done", "cancelled"),
         "done": ("in_progress",), "cancelled": ("scheduled",)}
PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_PHOTO = 4_000_000
MAX_PHOTOS_PER_JOB = 30


def _snap(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    return value


def _view(r, photos: int = 0, invoice: dict | None = None) -> dict:
    c = r["contact"]
    c = json.loads(c) if isinstance(c, str) else (c or {})
    d = {k: r[k] for k in ("title", "address", "assignee", "status", "notes", "number")}
    d.update(id=str(r["id"]), contact=c, photos=photos,
             case_id=str(r["case_id"]) if r["case_id"] else None,
             quotation_id=str(r["quotation_id"]) if r["quotation_id"] else None,
             appointment_id=str(r["appointment_id"]) if r["appointment_id"] else None,
             invoice_id=str(r["invoice_id"]) if r["invoice_id"] else None,
             scheduled_at=r["scheduled_at"].isoformat() if r["scheduled_at"] else None,
             done_at=r["done_at"].isoformat() if r["done_at"] else None,
             created_at=r["created_at"].isoformat())
    d["invoice_offer"] = bool(r["status"] == "done" and r["quotation_id"] and not r["invoice_id"])
    if invoice:
        d["invoice"] = invoice
    return d


async def _next_number(conn, tenant_id) -> int:
    await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1,0))", f"job:{tenant_id}")
    return int(await conn.fetchval("SELECT COALESCE(max(number),0)+1 FROM jobs WHERE tenant_id=$1", tenant_id))


async def create_from_quote(tenant_id, quote: dict) -> dict | None:
    """The job for an accepted quote. Idempotent: a second accept returns the same job. Never raises."""
    try:
        existing = await db.pool().fetchrow("SELECT * FROM jobs WHERE quotation_id=$1", quote["id"])
        if existing:
            return dict(existing)
        contact = quote.get("contact") or {}
        if isinstance(contact, str):
            contact = json.loads(contact or "{}")
        case_id = None
        if contact.get("email") or contact.get("phone"):
            from . import casetimeline
            tenant = await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", tenant_id)
            case = await casetimeline.reconcile(
                tenant_id, phone=contact.get("phone", ""), email=contact.get("email", ""), name=contact.get("name", ""),
                company=contact.get("company", ""), default_cc=casetimeline.tenant_country_code(dict(tenant) if tenant else None),
                source="job")
            case_id = case["id"] if case else None
        appt = None
        if quote.get("lead_id"):
            appt = await db.pool().fetchval(
                "SELECT id FROM appointments WHERE tenant_id=$1 AND lead_id=$2 AND status='booked' "
                "ORDER BY starts_at LIMIT 1", tenant_id, quote["lead_id"])
        async with db.pool().acquire() as conn:
            async with conn.transaction():
                n = await _next_number(conn, tenant_id)
                row = await conn.fetchrow(
                    "INSERT INTO jobs(tenant_id,number,title,address,contact,case_id,quotation_id,appointment_id,scheduled_at) "
                    "VALUES($1,$2,$3,$4,$5::jsonb,$6,$7,$8,(SELECT starts_at FROM appointments WHERE id=$8)) "
                    "ON CONFLICT DO NOTHING RETURNING *",
                    tenant_id, n, str(quote.get("title") or "Job")[:200], str(contact.get("address") or "")[:300],
                    json.dumps({k: contact.get(k, "") for k in ("name", "email", "phone", "company")}),
                    case_id, quote["id"], appt)
        return dict(row) if row else dict(await db.pool().fetchrow("SELECT * FROM jobs WHERE quotation_id=$1", quote["id"]))
    except Exception:  # noqa: BLE001  accepting a quote must never fail because of its job
        return None


class JobIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    address: str = Field(default="", max_length=300)
    assignee: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=5000)
    scheduled_at: datetime | None = None
    contact_name: str = Field(default="", max_length=120)
    contact_email: str = Field(default="", max_length=200)
    contact_phone: str = Field(default="", max_length=40)
    case_id: UUID | None = None
    quotation_id: UUID | None = None
    appointment_id: UUID | None = None


class JobPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    address: str | None = Field(default=None, max_length=300)
    assignee: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=5000)
    scheduled_at: datetime | None = None
    status: str | None = Field(default=None, pattern=r"^(scheduled|in_progress|done|cancelled)$")


async def _own(tenant_id, table, rid):
    if rid and not await db.pool().fetchval(f"SELECT 1 FROM {table} WHERE id=$1 AND tenant_id=$2", rid, tenant_id):
        raise HTTPException(404, "That record is not in your business")


async def _get(user, job_id) -> dict:
    r = await db.pool().fetchrow("SELECT * FROM jobs WHERE id=$1 AND tenant_id=$2", job_id, user["tenant_id"])
    if not r:
        raise HTTPException(404, "Job not found")
    return dict(r)


@router.get("")
async def list_jobs(status: str = "", user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch(
        "SELECT j.*, (SELECT count(*) FROM job_photos p WHERE p.job_id=j.id) AS pc FROM jobs j "
        "WHERE j.tenant_id=$1 AND ($2='' OR j.status=$2) ORDER BY j.created_at DESC LIMIT 300",
        user["tenant_id"], status)
    return {"jobs": [_view(r, r["pc"]) for r in rows]}


@router.get("/{job_id}")
async def one(job_id: UUID, user: dict = Depends(owner_auth.current_user)):
    r = await _get(user, job_id)
    inv = None
    if r["quotation_id"]:
        i = await db.pool().fetchrow("SELECT number,public_token,status,total_cents,currency FROM invoices WHERE quotation_id=$1", r["quotation_id"])
        inv = {**dict(i), "link": f"/invoice/{i['public_token']}"} if i else None
    n = await db.pool().fetchval("SELECT count(*) FROM job_photos WHERE job_id=$1", job_id)
    return _view(r, n, inv)


@router.post("")
async def create(body: JobIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    t = user["tenant_id"]
    await _own(t, "customer_cases", body.case_id)
    await _own(t, "quotations", body.quotation_id)
    await _own(t, "appointments", body.appointment_id)
    contact = {"name": body.contact_name, "email": body.contact_email, "phone": body.contact_phone}
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            n = await _next_number(conn, t)
            try:
                r = await conn.fetchrow(
                    "INSERT INTO jobs(tenant_id,number,title,address,assignee,notes,scheduled_at,contact,case_id,quotation_id,appointment_id) "
                    "VALUES($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9,$10,$11) RETURNING *",
                    t, n, body.title.strip(), body.address, body.assignee, body.notes, body.scheduled_at,
                    json.dumps(contact), body.case_id, body.quotation_id, body.appointment_id)
            except Exception as exc:  # unique-per-quote
                raise HTTPException(409, "That quote already has a job") from exc
    return _view(r)


@router.patch("/{job_id}")
async def update(job_id: UUID, body: JobPatch, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    cur = await _get(user, job_id)
    changes = body.model_dump(exclude_unset=True)
    st = changes.pop("status", None)
    if st and st != cur["status"]:
        if st not in MOVES[cur["status"]]:
            raise HTTPException(409, f"A {cur['status'].replace('_', ' ')} job cannot go to {st.replace('_', ' ')}")
    sets, args = [], [job_id, user["tenant_id"]]
    for k, v in changes.items():
        args.append(v.strip() if isinstance(v, str) and k == "title" else v)
        sets.append(f"{k}=${len(args)}")
    if st and st != cur["status"]:
        args.append(st)
        sets.append(f"status=${len(args)}")
        sets.append("done_at=now()" if st == "done" else "done_at=NULL")
    if not sets:
        return _view(cur)
    touched = set(changes)
    if st:
        touched |= {"status", "done_at"}
    before = {k: _snap(cur[k]) for k in touched}
    r = await db.pool().fetchrow(
        f"UPDATE jobs SET {', '.join(sets)}, updated_at=now() WHERE id=$1 AND tenant_id=$2 RETURNING *", *args)
    after = {k: _snap(r[k]) for k in touched}
    await undo.push(user["tenant_id"], actor=user.get("email") or "owner",
                    label=f"Job {r['number']}: " + ", ".join(sorted(touched)),
                    kind="restore_job", payload={"job_id": str(job_id), "before": before, "after": after})
    n = await db.pool().fetchval("SELECT count(*) FROM job_photos WHERE job_id=$1", job_id)
    return _view(r, n)


@router.post("/{job_id}/invoice")
async def invoice_job(job_id: UUID, user: dict = Depends(owner_auth.current_user)):
    """Issue the invoice for a finished job's quote (once)."""
    owner_auth.require_role(user, "owner")
    from . import invoices, quotations
    j = await _get(user, job_id)
    if j["status"] != "done":
        raise HTTPException(409, "Mark the job done first")
    if not j["quotation_id"]:
        raise HTTPException(409, "This job has no quote to invoice. Make a quote first.")
    q = await db.pool().fetchrow("SELECT * FROM quotations WHERE id=$1 AND tenant_id=$2", j["quotation_id"], user["tenant_id"])
    inv = await db.pool().fetchrow("SELECT * FROM invoices WHERE quotation_id=$1", j["quotation_id"])
    if not inv:
        tenant = await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"])
        inv = await invoices.issue(quotations.view(q), dict(tenant), "full")
    await db.pool().execute("UPDATE jobs SET invoice_id=$2, updated_at=now() WHERE id=$1", job_id, inv["id"])
    return {"invoice_id": str(inv["id"]), "number": inv["number"], "link": f"/invoice/{inv['public_token']}"}


@router.post("/{job_id}/photos")
async def add_photo(job_id: UUID, request: Request, caption: str = "",
                    user: dict = Depends(owner_auth.current_user)):
    """Raw image body (Content-Type image/jpeg|png|webp), caption in the query: no multipart dependency."""
    owner_auth.require_role(user, "editor")
    await _get(user, job_id)
    ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if ctype not in PHOTO_TYPES:
        raise HTTPException(415, "Photos must be JPEG, PNG or WebP")
    if int(request.headers.get("content-length") or 0) > MAX_PHOTO:
        raise HTTPException(413, "That photo is over 4 MB")
    data = await request.body()
    if len(data) > MAX_PHOTO:
        raise HTTPException(413, "That photo is over 4 MB")
    if await db.pool().fetchval("SELECT count(*) FROM job_photos WHERE job_id=$1", job_id) >= MAX_PHOTOS_PER_JOB:
        raise HTTPException(409, "This job already has 30 photos")
    pid = await db.pool().fetchval(
        "INSERT INTO job_photos(tenant_id,job_id,content_type,caption,data) VALUES($1,$2,$3,$4,$5) RETURNING id",
        user["tenant_id"], job_id, ctype, caption[:200], data)
    return {"id": str(pid)}


@router.get("/{job_id}/photos")
async def photos(job_id: UUID, user: dict = Depends(owner_auth.current_user)):
    await _get(user, job_id)
    rows = await db.pool().fetch("SELECT id,caption,content_type,created_at FROM job_photos WHERE job_id=$1 ORDER BY created_at", job_id)
    return {"photos": [{"id": str(r["id"]), "caption": r["caption"], "content_type": r["content_type"]} for r in rows]}


@router.get("/{job_id}/photos/{photo_id}")
async def photo(job_id: UUID, photo_id: UUID, user: dict = Depends(owner_auth.current_user)):
    r = await db.pool().fetchrow(
        "SELECT content_type,data FROM job_photos WHERE id=$1 AND job_id=$2 AND tenant_id=$3", photo_id, job_id, user["tenant_id"])
    if not r:
        raise HTTPException(404, "Photo not found")
    return Response(bytes(r["data"]), media_type=r["content_type"], headers={"Content-Security-Policy": "default-src 'none'", "X-Content-Type-Options": "nosniff"})
