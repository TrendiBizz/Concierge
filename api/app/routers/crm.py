"""CRM, pipeline, tasks, companies, contacts, calendar, scoring/SLA, revenue, business profile,
and payment/billing-glue routes.

Moved out of app/main.py unchanged; paths and behaviour are identical. main.py re-exports the
handlers, helpers, and request models so existing imports (tests, tooling) keep working.
"""
import asyncio
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .. import (
    automation, calendar_connection, casetimeline, dashboard, db, demo_data, case_policy, ical, llm,
    owner_ask, owner_auth, portability, public_fetch, quotations, quote_payments, revenue, sales, scoring,
    sla, tasks, tenants, undo, voice_records,
)
from ..security import require_admin

router = APIRouter()
admin = [Depends(require_admin)]


def _main():
    return sys.modules[__package__.rsplit(".", 1)[0] + ".main"]


# ------------------------------------------------------------------ models & helpers
class LeadUpdate(BaseModel):
    status: Literal["new", "contacted", "booked", "won", "lost"] | None = None
    notes: str | None = Field(default=None, max_length=4000)
    value_cents: int | None = Field(default=None, ge=0, le=100_000_000)
    lost_reason: str | None = Field(default=None, max_length=300)   # only used together with status = lost
    next_action_at: datetime | None = None                          # also moves the lead's follow-up to-do

    @field_validator("next_action_at")
    @classmethod
    def _aware(cls, value):
        return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


class AppointmentUpdate(BaseModel):
    status: Literal["booked", "completed", "cancelled", "no_show"]


def _aware(value):
    """A date typed without a timezone is taken as UTC, so it can never be misread as local time."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    notes: str = Field(default="", max_length=2000)
    due_at: datetime | None = None
    lead_id: str | None = None

    @field_validator("due_at")
    @classmethod
    def _aware(cls, value):
        return _aware(value)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)
    due_at: datetime | None = None
    status: Literal["open", "done"] | None = None

    @field_validator("due_at")
    @classmethod
    def _aware(cls, value):
        return _aware(value)


# ------------------------------------------------------------------ admin CRM / scoring / SLA / tasks / calendar
@router.get("/admin/tenants/{slug}/scoring", dependencies=admin)
async def admin_scoring(slug: str):
    """The scoring weights in force for this client, with defaults, for the dashboard editor."""
    tenant = await _main()._require_tenant(slug)
    return {"weights": scoring.describe(tenant)}


@router.post("/admin/tenants/{slug}/rescore", dependencies=admin)
async def admin_rescore(slug: str):
    """Recompute every lead's score with the client's current weights."""
    tenant = await _main()._require_tenant(slug)
    return await scoring.rescore_tenant(tenant)


@router.get("/admin/tenants/{slug}/sla", dependencies=admin)
async def admin_sla(slug: str):
    """Response-time settings and the leads currently waiting longer than the target."""
    tenant = await _main()._require_tenant(slug)
    waiting = await sla.overdue(tenant)
    return {
        "sla_minutes": tenant.get("sla_minutes") or 0,
        "sla_min_score": tenant.get("sla_min_score") if tenant.get("sla_min_score") is not None else 70,
        "waiting": [
            {
                "id": str(w["id"]), "name": w["name"], "phone": w["phone"], "email": w["email"],
                "message": w["message"], "channel": w["channel"], "score": w["score"],
                "score_label": w["score_label"], "reasons": scoring.reasons_of(w),
                "minutes_waiting": w["minutes_waiting"], "alerted": w["sla_alerted_at"] is not None,
                "created_at": w["created_at"].isoformat(),
            }
            for w in waiting
        ],
    }


@router.get("/admin/tenants/{slug}/tasks", dependencies=admin)
async def admin_list_tasks(slug: str, status: Literal["open", "done", "all"] = "open"):
    tenant = await _main()._require_tenant(slug)
    return await tasks.list_tasks(tenant["id"], status)


@router.post("/admin/tenants/{slug}/tasks", dependencies=admin, status_code=201)
async def admin_create_task(slug: str, body: TaskCreate):
    tenant = await _main()._require_tenant(slug)
    if body.lead_id:
        try:
            found = await db.pool().fetchval("SELECT 1 FROM leads WHERE id = $1::uuid AND tenant_id = $2", body.lead_id, tenant["id"])
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid lead id")
        if not found:
            raise HTTPException(status_code=404, detail="Unknown lead")
    try:
        return await tasks.create(tenant["id"], body.title, body.notes, body.due_at, lead_id=body.lead_id)
    except tasks.TaskError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.patch("/admin/tasks/{task_id}", dependencies=admin)
async def admin_update_task(task_id: int, body: TaskUpdate):
    try:
        row = await tasks.update(task_id, body.model_dump(exclude_unset=True))
    except tasks.TaskError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if row is None:
        raise HTTPException(status_code=404, detail="Unknown to-do")
    return row


@router.delete("/admin/tasks/{task_id}", dependencies=admin)
async def admin_delete_task(task_id: int):
    if not await tasks.delete(task_id):
        raise HTTPException(status_code=404, detail="Unknown to-do")
    return {"deleted": True}


@router.get("/admin/tenants/{slug}/pipeline", dependencies=admin)
async def admin_pipeline(slug: str):
    return await sales.pipeline(await _main()._require_tenant(slug))


@router.get("/admin/tenants/{slug}/sales-summary", dependencies=admin)
async def admin_sales_summary(slug: str, days: int = 7):
    return await sales.summary(await _main()._require_tenant(slug), min(max(days, 1), 365))


@router.post("/admin/tenants/{slug}/demo-data", dependencies=admin)
async def admin_demo_data(slug: str):
    """Fill a test-* business with sample CRM, inbox, calendar, quotes and invoices (idempotent)."""
    try:
        demo_data.check_slug(slug)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return await demo_data.seed(await _main()._require_tenant(slug))


@router.get("/owner/dashboard/layout")
async def owner_dashboard_layout(user: dict = Depends(owner_auth.current_user)):
    return {"widgets": await dashboard.get_layout(user["tenant_id"]),
            "catalogue": [{"id": i, "label": l, "kind": k} for i, l, k in dashboard.WIDGETS]}


@router.put("/owner/dashboard/layout")
async def owner_dashboard_layout_save(body: dict, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    items = body.get("widgets")
    if not isinstance(items, list) or len(items) > 60:
        raise HTTPException(422, "widgets must be a list")
    try:
        return {"widgets": await dashboard.save_layout(user["tenant_id"], items)}
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.delete("/owner/dashboard/layout")
async def owner_dashboard_layout_reset(user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    await db.pool().execute("DELETE FROM dashboard_layouts WHERE tenant_id=$1", user["tenant_id"])
    return {"widgets": dashboard.default_layout()}


@router.get("/owner/dashboard")
async def owner_dashboard(days: int = 30, date_from: str = "", date_to: str = "", compare: str = "previous",
                          user: dict = Depends(owner_auth.current_user)):
    """Last `days`, or a custom range (`date_from`/`date_to` as YYYY-MM-DD, end day included), with the trend
    measured against the equal period before (`compare=previous`) or the same dates a year ago (`compare=year`)."""
    if compare not in ("previous", "year"):
        raise HTTPException(422, "compare must be previous or year")
    start = end = None
    if date_from or date_to:
        try:
            start = datetime.fromisoformat(date_from).replace(tzinfo=timezone.utc)
            end = datetime.fromisoformat(date_to).replace(tzinfo=timezone.utc) + timedelta(days=1)
        except ValueError:
            raise HTTPException(422, "Dates must look like 2026-12-31")
    try:
        return await dashboard.build(user["tenant_id"], days, start, end, compare)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get("/owner/sample-data")
async def owner_sample_data(user: dict = Depends(owner_auth.current_user)):
    """Whether this business is showing sample data (so the portal can label it and offer to clear it)."""
    return {"present": await demo_data.has_sample_data(user["tenant_id"])}


@router.post("/owner/sample-data")
async def owner_load_sample_data(user: dict = Depends(owner_auth.current_user)):
    """Let a brand-new owner look around a populated Concierge. Marked sample rows, one-click clear, refused once real enquiries exist."""
    owner_auth.require_role(user, "owner")
    row = await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"])
    try:
        await demo_data.seed(dict(row), own_empty_business=True)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"present": True}


@router.delete("/owner/sample-data")
async def owner_clear_sample_data(user: dict = Depends(owner_auth.current_user)):
    """Remove the sample data only. Real enquiries, contacts and quotes are never matched."""
    owner_auth.require_role(user, "owner")
    row = await db.pool().fetchrow("SELECT id, slug, name FROM tenants WHERE id=$1", user["tenant_id"])
    await demo_data.clear(dict(row))
    return {"present": False}


@router.get("/api/v1/calendar/{token}.ics")
async def calendar_feed(token: str):
    """Read-only appointment feed to subscribe to from Google / Apple / Outlook Calendar. The token is the credential."""
    tenant = await tenants.get_by_calendar_token(token)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Unknown calendar")
    rows = await db.pool().fetch(
        "SELECT * FROM appointments WHERE tenant_id = $1 AND starts_at > now() - interval '30 days' ORDER BY starts_at",
        tenant["id"],
    )
    return Response(
        content=ical.build(tenant, [dict(r) for r in rows]),
        media_type="text/calendar; charset=utf-8",
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.patch("/admin/leads/{lead_id}", dependencies=admin)
async def admin_update_lead(lead_id: str, body: LeadUpdate):
    data = body.model_dump(exclude_unset=True)
    data = {k: v for k, v in data.items() if v is not None}
    if not data:
        raise HTTPException(status_code=400, detail="Nothing to update")
    status = data.pop("status", None)
    reason = data.pop("lost_reason", "") or ""
    row = None
    try:
        if data:
            parts = [f"{col} = ${i}" for i, col in enumerate(data, start=2)]
            row = await db.pool().fetchrow(
                f"UPDATE leads SET {', '.join(parts)}, updated_at = now() WHERE id = $1::uuid RETURNING *",
                lead_id, *data.values(),
            )
            if row is None:
                raise LookupError
        if status:
            row = await sales.change_status(lead_id, status, reason)  # records history, tidies the follow-up
            if row is None:
                raise LookupError
        if "next_action_at" in data and row is not None:
            await tasks.set_follow_up_due(dict(row), data["next_action_at"])
    except LookupError:
        raise HTTPException(status_code=404, detail="Unknown lead")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid lead id")
    return dict(row)


@router.get("/admin/tenants/{slug}/appointments", dependencies=admin)
async def admin_appointments(slug: str, status: str | None = None, limit: int = 100):
    tenant = await _main()._require_tenant(slug)
    rows = await db.pool().fetch(
        "SELECT * FROM appointments WHERE tenant_id = $1 AND ($2::text IS NULL OR status = $2) "
        "ORDER BY starts_at DESC LIMIT $3",
        tenant["id"], status, min(max(limit, 1), 500),
    )
    return [dict(r) for r in rows]


@router.patch("/admin/appointments/{appointment_id}", dependencies=admin)
async def admin_update_appointment(appointment_id: str, body: AppointmentUpdate):
    try:
        row = await db.pool().fetchrow(
            "UPDATE appointments SET status = $2 WHERE id = $1::uuid RETURNING *", appointment_id, body.status
        )
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid appointment id")
    if row is None:
        raise HTTPException(status_code=404, detail="Unknown appointment")
    appt = dict(row)
    tenant = await tenants.get_by_id(appt["tenant_id"])
    await automation.on_appointment_status(tenant, appt, body.status)
    if body.status in ("cancelled", "no_show"):
        await calendar_connection.sync_one(appt["id"])
    return appt


# ------------------------------------------------------------------ owner CRM, tasks, companies & contacts
@router.get("/owner/crm")
async def owner_crm(
    limit: int = 200,
    user: dict = Depends(owner_auth.current_user),
):
    m = _main()
    tenant = await tenants.ensure_calendar_token(await m._require_tenant(user["slug"]))
    capped = min(max(limit, 1), 500)
    # Leads written without going through scoring (imports, seeded samples, older rows) sat at "cold 0" for
    # ever, which the board then showed as if it were a real verdict. Score them the first time they are listed.
    if await db.pool().fetchval("SELECT 1 FROM leads WHERE tenant_id=$1 AND scored_at IS NULL LIMIT 1", user["tenant_id"]):
        await scoring.rescore_tenant(tenant, unscored_only=True)
    leads, appointments, todos = await asyncio.gather(
        m.admin_leads(user["slug"], limit=capped), admin_appointments(user["slug"], limit=capped),
        tasks.list_tasks(user["tenant_id"], "all"))
    return {"leads": leads, "appointments": appointments, "tasks": todos,
            "currency": (
                "NZD" if str(tenant.get("timezone") or "").startswith("Pacific/Auckland")
                else "AUD" if str(tenant.get("timezone") or "").startswith("Australia/")
                else "GBP" if str(tenant.get("timezone") or "").startswith("Europe/London")
                else "USD"
            ),
            "calendar_url": m._origin_of(m.settings.owner_portal_url) + "/api/v1/calendar/" + tenant["calendar_token"] + ".ics"}


@router.post("/owner/calendar/rotate-token")
async def owner_rotate_calendar_token(user: dict = Depends(owner_auth.current_user)):
    """Rotate the private ICS calendar feed URL if a link was shared accidentally."""
    import secrets
    owner_auth.require_role(user, "owner")
    m = _main()
    token = secrets.token_urlsafe(24)
    await db.pool().execute("UPDATE tenants SET calendar_token=$2 WHERE id=$1", user["tenant_id"], token)
    return {"calendar_url": m._origin_of(m.settings.owner_portal_url) + "/api/v1/calendar/" + token + ".ics"}


@router.get("/owner/crm/leads/{lead_id}/events")
async def owner_lead_events(lead_id: uuid.UUID, user: dict = Depends(owner_auth.current_user)):
    """Stage history for one lead."""
    exists = await db.pool().fetchval(
        "SELECT 1 FROM leads WHERE tenant_id=$1 AND id=$2", user["tenant_id"], lead_id)
    if not exists:
        raise HTTPException(404, "Enquiry not found")
    rows = await db.pool().fetch(
        "SELECT id, from_status, to_status, note, created_at FROM lead_events "
        "WHERE lead_id=$1 ORDER BY created_at DESC LIMIT 50",
        lead_id,
    )
    return {"events": [{**dict(r), "id": str(r["id"]), "created_at": r["created_at"].isoformat()} for r in rows]}


@router.get("/owner/crm/pipeline")
async def owner_crm_pipeline(user: dict = Depends(owner_auth.current_user)):
    """The sales board: every open lead grouped by stage, with per-stage and weighted value totals.

    Same engine as the admin dashboard (`sales.pipeline`), so the board, the report and the weekly
    summary can never disagree about what is in the pipeline.
    """
    tenant = await _main()._require_tenant(user["slug"])
    board = await sales.pipeline(tenant)
    raw = await db.pool().fetchval("SELECT stage_labels FROM tenants WHERE id=$1", user["tenant_id"])
    board["labels"] = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    return board


class OpportunityCreate(BaseModel):
    name: str = Field(default="", max_length=160)
    company: str = Field(default="", max_length=160)
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=40)
    message: str = Field(default="", max_length=2000)
    value_cents: int = Field(default=0, ge=0, le=100_000_000)


@router.post("/owner/crm/leads", status_code=201)
async def owner_create_opportunity(body: OpportunityCreate, user: dict = Depends(owner_auth.current_user)):
    """Add a deal the owner heard about offline (a walk-in, a referral) to the sales board."""
    owner_auth.require_role(user, "editor")
    if not any((body.name, body.company, body.email, body.phone, body.message)):
        raise HTTPException(status_code=422, detail="Add a name, company, email or phone")
    email = body.email.strip()
    phone = body.phone.strip()[:40]
    row = await db.pool().fetchrow(
        "INSERT INTO leads(tenant_id,name,company,email,phone,message,channel,status,value_cents) "
        "VALUES($1,$2,$3,$4,$5,$6,'manual','new',$7) RETURNING *",
        user["tenant_id"], body.name.strip(), body.company.strip(), email,
        phone, body.message.strip(), body.value_cents)
    lead = dict(row)
    if hasattr(db.pool(), "acquire"):
        try:
            from ..contact import is_email, normalize_phone
            tenant = await tenants.get_by_id(user["tenant_id"]) or {}
            cc = casetimeline.tenant_country_code(tenant)
            norm_phone = normalize_phone(phone, cc) or phone
            case = await casetimeline.reconcile(
                user["tenant_id"], phone=norm_phone, email=email if is_email(email) else "",
                name=body.name.strip(), company=body.company.strip(), default_cc=cc, source="manual",
            )
            case_id = case["id"] if case else None
            if norm_phone != phone or case_id is not None:
                await db.pool().execute(
                    "UPDATE leads SET phone=$2, case_id=COALESCE(case_id, $3) WHERE id=$1",
                    lead["id"], norm_phone, case_id,
                )
                lead["phone"] = norm_phone
                if case_id is not None:
                    lead["case_id"] = case_id
            lead = await scoring.apply(lead, weights=scoring.weights_for(tenant))
            await portability.emit(user["tenant_id"], "customer.enquiry", {
                "lead_id": str(lead["id"]), "channel": "manual", "name": lead["name"],
                "company": lead.get("company", ""), "phone": lead["phone"], "email": lead["email"],
                "message": (lead.get("message") or "")[:1000], "case_key": case["case_key"] if case else "",
            })
        except Exception:
            pass
    return lead


@router.get("/owner/crm/leads/{lead_id}/transcript")
async def owner_crm_transcript(lead_id: uuid.UUID, user: dict = Depends(owner_auth.current_user)):
    exists = await db.pool().fetchval(
        "SELECT 1 FROM leads WHERE tenant_id=$1 AND id=$2", user["tenant_id"], lead_id)
    if not exists:
        raise HTTPException(404, "Enquiry not found")
    rows = await db.pool().fetch(
        "SELECT m.role,m.content,m.created_at FROM leads l "
        "JOIN conversations c ON c.id=l.conversation_id AND c.tenant_id=l.tenant_id "
        "JOIN messages m ON m.conversation_id=c.id "
        "WHERE l.tenant_id=$1 AND l.id=$2 AND m.role IN ('user','assistant') "
        "ORDER BY m.id LIMIT 1000", user["tenant_id"], lead_id)
    return [dict(row) for row in rows] if rows else [
        {'role': 'user', 'content': row['original_text'], 'created_at': row['created_at']}
        for row in await db.pool().fetch('SELECT original_text,created_at FROM enquiry_sources WHERE tenant_id=$1 AND lead_id=$2 ORDER BY created_at', user['tenant_id'], lead_id)]


@router.get("/owner/crm/leads/{lead_id}/recordings")
async def owner_crm_recordings(lead_id: uuid.UUID, user: dict = Depends(owner_auth.current_user)):
    return await voice_records.recordings_for_lead(user["tenant_id"], lead_id)


@router.get("/owner/voice-recordings/{session_id}")
async def owner_voice_recording(session_id: uuid.UUID, user: dict = Depends(owner_auth.current_user)):
    row = await voice_records.audio_for_owner(user["tenant_id"], session_id)
    return _main().private_audio_response(row, "concierge-recording." + row["mime_type"].split("/")[1])


@router.post("/owner/voice-recordings/{session_id}/share")
async def owner_share_voice_recording(session_id: uuid.UUID, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    token = await voice_records.share(user["tenant_id"], session_id)
    return {"url": _main().settings.public_base_url.rstrip("/") + "/api/v1/voice/recordings/shared/" + token, "expires_in_hours": 24}


class VoiceCopyRequest(BaseModel):
    recipient: str = Field(min_length=1, max_length=254)
    channel: Literal["sms", "email"]
    content: Literal["text", "recording"]
    request_id: uuid.UUID
    session_id: uuid.UUID | None = None


@router.post("/owner/crm/leads/{lead_id}/deliver")
async def owner_deliver_voice_copy(lead_id: uuid.UUID, body: VoiceCopyRequest, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    tenant = await tenants.get_by_id(user["tenant_id"])
    return await voice_records.deliver(tenant, lead_id, **body.model_dump())


class OwnerTaskCreate(TaskCreate):
    pass


@router.get("/owner/tasks")
async def owner_tasks(status: Literal["open", "done", "all"] = "open",
                      user: dict = Depends(owner_auth.current_user)):
    """The owner's own to-do list. Tasks existed but only admins could reach them."""
    owner_auth.require_role(user, "viewer")
    return await tasks.list_tasks(user["tenant_id"], status)


@router.post("/owner/tasks", status_code=201)
async def owner_task_create(body: OwnerTaskCreate, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if body.lead_id:
        try:
            found = await db.pool().fetchval(
                "SELECT 1 FROM leads WHERE id=$1::uuid AND tenant_id=$2", body.lead_id, user["tenant_id"])
        except Exception:
            raise HTTPException(400, "Invalid lead id")
        if not found:
            raise HTTPException(404, "Unknown lead")
    try:
        return await tasks.create(user["tenant_id"], body.title, body.notes, body.due_at,
                                  lead_id=body.lead_id)
    except tasks.TaskError as exc:
        raise HTTPException(400, str(exc))


@router.patch("/owner/tasks/{task_id}")
async def owner_task_update(task_id: int, body: TaskUpdate,
                            user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if not await db.pool().fetchval("SELECT 1 FROM tasks WHERE id=$1 AND tenant_id=$2",
                                    task_id, user["tenant_id"]):
        raise HTTPException(404, "Unknown to-do")
    try:
        row = await tasks.update(task_id, body.model_dump(exclude_unset=True))
    except tasks.TaskError as exc:
        raise HTTPException(400, str(exc))
    if row is None:
        raise HTTPException(404, "Unknown to-do")
    return row


@router.delete("/owner/tasks/{task_id}")
async def owner_task_delete(task_id: int, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if not await db.pool().fetchval("SELECT 1 FROM tasks WHERE id=$1 AND tenant_id=$2",
                                    task_id, user["tenant_id"]):
        raise HTTPException(404, "Unknown to-do")
    return {"deleted": await tasks.delete(task_id)}


class CompanyBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    domain: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=1000)


class CompanyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    domain: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)
    parent_id: str | None = None


class Assignee(BaseModel):
    user_id: str | None = None


async def _require_member(tenant_id, user_id: str) -> str | None:
    """An assignee must be someone who can actually get in to this workspace."""
    if user_id in (None, "", "unassigned"):
        return None
    try:
        found = await db.pool().fetchval(
            "SELECT id FROM tenant_users WHERE id=$1::uuid AND tenant_id=$2 AND active", user_id, tenant_id)
    except Exception:
        raise HTTPException(400, "Invalid team member id")
    if not found:
        raise HTTPException(404, "That person is not on your team")
    return str(found)


async def _require_company(tenant_id, company_id: str) -> str:
    try:
        found = await db.pool().fetchval(
            "SELECT id FROM companies WHERE id=$1::uuid AND tenant_id=$2", company_id, tenant_id)
    except Exception:
        raise HTTPException(400, "Invalid company id")
    if not found:
        raise HTTPException(404, "Unknown company")
    return str(found)


@router.get("/owner/companies")
async def owner_companies(user: dict = Depends(owner_auth.current_user)):
    """Companies, each with the people and open value attached to it."""
    rows = await db.pool().fetch(
        """
        SELECT c.id, c.name, c.domain, c.notes, c.parent_id,
               (SELECT count(*) FROM customer_cases k WHERE k.company_id = c.id) AS contacts,
               (SELECT count(*) FROM leads l JOIN customer_cases k ON l.case_id = k.id
                 WHERE k.company_id = c.id AND l.status IN ('new','contacted','booked')) AS open_deals,
               (SELECT coalesce(sum(l.value_cents),0) FROM leads l JOIN customer_cases k ON l.case_id = k.id
                 WHERE k.company_id = c.id AND l.status IN ('new','contacted','booked')) AS open_value_cents
          FROM companies c WHERE c.tenant_id = $1 ORDER BY c.name
        """, user["tenant_id"])
    return [dict(row) for row in rows]


@router.post("/owner/companies", status_code=201)
async def owner_company_create(body: CompanyBody, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    try:
        row = await db.pool().fetchrow(
            "INSERT INTO companies (tenant_id, name, domain, notes) VALUES ($1,$2,$3,$4) RETURNING *",
            user["tenant_id"], body.name.strip(), body.domain.strip(), body.notes.strip())
    except Exception:
        raise HTTPException(409, "You already have a company with that name")
    return dict(row)


@router.patch("/owner/companies/{company_id}")
async def owner_company_update(company_id: str, body: CompanyUpdate,
                               user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    sent = body.model_dump(exclude_unset=True)
    # `parent_id: null` is a real instruction ("stand this company on its own"), not an absent
    # value. Filtering None out of everything made un-nesting impossible: the route answered
    # "Nothing to update" and the page silently left the old parent in place.
    fields = {k: v for k, v in sent.items() if v is not None or k == "parent_id"}
    if not fields:
        raise HTTPException(400, "Nothing to update")
    if "parent_id" in fields:
        fields["parent_id"] = (await _require_company(user["tenant_id"], fields["parent_id"])
                               if fields["parent_id"] else None)
    parts = [f"{col} = ${i}" for i, col in enumerate(fields, start=3)]
    row = await db.pool().fetchrow(
        f"UPDATE companies SET {', '.join(parts)}, updated_at = now() "
        "WHERE id = $1::uuid AND tenant_id = $2 RETURNING *",
        company_id, user["tenant_id"], *fields.values())
    if row is None:
        raise HTTPException(404, "Unknown company")
    return dict(row)


@router.delete("/owner/companies/{company_id}")
async def owner_company_delete(company_id: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    gone = await db.pool().fetchval(
        "DELETE FROM companies WHERE id=$1::uuid AND tenant_id=$2 RETURNING id",
        company_id, user["tenant_id"])
    if gone is None:
        raise HTTPException(404, "Unknown company")
    return {"deleted": True}


@router.put("/owner/contacts/{case_key}/company")
async def owner_contact_company(case_key: str, body: dict,
                                user: dict = Depends(owner_auth.current_user)):
    """Put a person inside a company, or take them out of one."""
    owner_auth.require_role(user, "editor")
    company_id = await _require_company(user["tenant_id"], body.get("company_id")) if body.get("company_id") else None
    row = await db.pool().fetchrow(
        "UPDATE customer_cases SET company_id=$3, updated_at=now() "
        "WHERE tenant_id=$1 AND case_key=$2 RETURNING case_key",
        user["tenant_id"], case_key.strip().lower()[:200], company_id)
    if row is None:
        raise HTTPException(404, "Unknown contact")
    return {"case_key": row["case_key"], "company_id": company_id}


@router.put("/owner/contacts/{case_key}/assignee")
async def owner_contact_assignee(case_key: str, body: Assignee,
                                 user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    assignee = await _require_member(user["tenant_id"], body.user_id)
    row = await db.pool().fetchrow(
        "UPDATE customer_cases SET assigned_to=$3, updated_at=now() "
        "WHERE tenant_id=$1 AND case_key=$2 RETURNING case_key",
        user["tenant_id"], case_key.strip().lower()[:200], assignee)
    if row is None:
        raise HTTPException(404, "Unknown contact")
    return {"case_key": row["case_key"], "assigned_to": assignee}


@router.put("/owner/crm/leads/{lead_id}/assignee")
async def owner_lead_assignee(lead_id: str, body: Assignee,
                              user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    assignee = await _require_member(user["tenant_id"], body.user_id)
    try:
        row = await db.pool().fetchrow(
            "UPDATE leads SET assigned_to=$3, updated_at=now() "
            "WHERE id=$1::uuid AND tenant_id=$2 RETURNING id, assigned_to",
            lead_id, user["tenant_id"], assignee)
    except Exception:
        raise HTTPException(404, "Enquiry not found")
    if row is None:
        raise HTTPException(404, "Enquiry not found")
    return {"id": str(row["id"]),
            "assigned_to": str(row["assigned_to"]) if row["assigned_to"] else None}


class BulkAssign(BaseModel):
    case_keys: list[str] = Field(min_length=1, max_length=200)
    user_id: str | None = None


@router.post("/owner/contacts/bulk-assign")
async def owner_contacts_bulk_assign(body: BulkAssign, user: dict = Depends(owner_auth.current_user)):
    """Give a batch of people the same owner, or take the owner off all of them.

    A team that cannot reassign twenty contacts at once will not use ownership at all.
    """
    owner_auth.require_role(user, "editor")
    assignee = await _require_member(user["tenant_id"], body.user_id)
    keys = [key.strip().lower()[:200] for key in body.case_keys if key.strip()]
    updated = await db.pool().fetch(
        "UPDATE customer_cases SET assigned_to=$3, updated_at=now() "
        "WHERE tenant_id=$1 AND case_key = ANY($2::text[]) RETURNING case_key",
        user["tenant_id"], keys, assignee)
    return {"updated": len(updated), "assigned_to": assignee, "case_keys": [r["case_key"] for r in updated]}


def _csv_row(*cells) -> str:
    out = []
    for cell in cells:
        text = "" if cell is None else str(cell)
        out.append('"' + text.replace('"', '""') + '"' if any(ch in text for ch in ',"\n') else text)
    return ",".join(out)


@router.get("/owner/reports/export.csv")
async def owner_reports_export(days: int = 30, user: dict = Depends(owner_auth.current_user)):
    """What a business needs to hand to an accountant or a spreadsheet.

    The reports page could show the numbers but not let them leave, and it had no lost-reason or
    source breakdown at all -- the two questions every owner asks first.
    """
    owner_auth.require_role(user, "viewer")
    rows = await db.pool().fetch(
        """
        SELECT l.status, l.channel, l.lost_reason, count(*) AS enquiries,
               coalesce(sum(l.value_cents),0) AS value_cents
          FROM leads l
         WHERE l.tenant_id = $1 AND l.created_at > now() - make_interval(days => $2)
         GROUP BY l.status, l.channel, l.lost_reason
         ORDER BY l.status, enquiries DESC
        """, user["tenant_id"], max(1, min(days, 365)))
    quotes = await db.pool().fetch(
        """
        SELECT status, count(*) AS quotes, coalesce(sum(total_cents),0) AS total_cents
          FROM quotations WHERE tenant_id = $1 AND created_at > now() - make_interval(days => $2)
         GROUP BY status ORDER BY status
        """, user["tenant_id"], max(1, min(days, 365)))
    lines = ["section,stage_or_status,channel,lost_reason,count,value_cents"]
    for row in rows:
        lines.append(_csv_row("enquiries", row["status"], row["channel"], row["lost_reason"],
                              row["enquiries"], row["value_cents"]))
    for row in quotes:
        lines.append(_csv_row("quotes", row["status"], "", "", row["quotes"], row["total_cents"]))
    return Response("\n".join(lines) + "\n", media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=concierge-report.csv"})


@router.patch("/owner/crm/leads/{lead_id}")
async def owner_crm_update(lead_id: str, body: LeadUpdate, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    try:
        exists = await db.pool().fetchval("SELECT 1 FROM leads WHERE tenant_id=$1 AND id=$2::uuid",
                                          user["tenant_id"], lead_id)
    except Exception:
        raise HTTPException(404, "Enquiry not found")
    if not exists:
        raise HTTPException(404, "Enquiry not found")
    fields = ("status", "value_cents", "notes", "lost_reason", "next_action_at")
    before_row = await db.pool().fetchrow(
        "SELECT status,value_cents,notes,lost_reason,next_action_at FROM leads WHERE id=$1::uuid AND tenant_id=$2",
        lead_id, user["tenant_id"])
    before = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(before_row).items()}
    updated = await admin_update_lead(lead_id, body)
    after_row = await db.pool().fetchrow(
        "SELECT status,value_cents,notes,lost_reason,next_action_at FROM leads WHERE id=$1::uuid AND tenant_id=$2",
        lead_id, user["tenant_id"])
    after = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(after_row).items()}
    changed = {k for k in fields if before[k] != after[k]}
    if changed:
        await undo.push(user["tenant_id"], actor=user.get("email") or "owner",
                        label="Enquiry: " + ", ".join(sorted(changed)), kind="restore_lead",
                        payload={"id": lead_id,
                                 "before": {k: before[k] for k in changed},
                                 "after": {k: after[k] for k in changed}})
    if body.status:
        await db.pool().execute(
            "UPDATE lead_events SET actor=$2 WHERE lead_id=$1::uuid AND actor='' "
            "AND id = (SELECT max(id) FROM lead_events WHERE lead_id=$1::uuid)",
            lead_id, user.get("email") or "")
    return updated


class CaseTakeoverRequest(BaseModel):
    paused: bool


@router.get("/owner/crm/leads/{lead_id}/case")
async def owner_lead_case(lead_id: str, user: dict = Depends(owner_auth.current_user)):
    """The customer's unified case: every channel, one history, plus the response deadline.

    Scoped to the caller's tenant by joining through `leads`, so a lead id from another business
    resolves to nothing rather than to their data.
    """
    tenant = await tenants.get_by_id(user["tenant_id"])
    lead = await db.pool().fetchrow(
        "SELECT id, case_id, name, phone, email, message, status, created_at, channel "
        "FROM leads WHERE tenant_id=$1 AND id=$2::uuid",
        user["tenant_id"], lead_id)
    if not lead:
        raise HTTPException(404, "Enquiry not found")

    events = []
    case = None
    if lead["case_id"]:
        case = await db.pool().fetchrow(
            "SELECT case_key, primary_phone, primary_email, automation_paused, takeover_at "
            "FROM customer_cases WHERE tenant_id=$1 AND id=$2",
            user["tenant_id"], lead["case_id"])
        if case:
            events = await casetimeline.timeline(
                user["tenant_id"], case["case_key"], limit=200)

    return {
        "lead_id": str(lead["id"]),
        "case_key": case["case_key"] if case else None,
        "automation_paused": bool(case["automation_paused"]) if case else False,
        "takeover_at": case["takeover_at"].isoformat() if case and case["takeover_at"] else None,
        "channels_seen": sorted({e["channel"] for e in events}),
        "event_count": len(events),
        "events": [
            {
                "channel": e["channel"],
                "direction": e["direction"],
                "body": e["body"],
                "occurred_at": e["occurred_at"].isoformat() if e["occurred_at"] else None,
                "answered_at": e["answered_at"].isoformat() if e["answered_at"] else None,
            }
            for e in events
        ],
        "deadline": case_policy.deadline_state(
            tenant or {}, {"created_at": lead["created_at"]}),
    }


class ContactTakeover(BaseModel):
    paused: bool
    reason: str = ""


class PaymentSettings(BaseModel):
    instructions: str = ""
    url: str = ""


class QuotePaymentAction(BaseModel):
    action: str = "confirm"       # confirm | waive
    reference: str = ""


@router.get("/owner/revenue")
async def owner_revenue(days: int = 30, user: dict = Depends(owner_auth.current_user)):
    """What the AI brought in, in money, with the previous period beside it."""
    return await revenue.report(user["tenant_id"], days)


class BusinessDetails(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=160)
    gst_number: str = Field(default='', max_length=32)
    nzbn: str = Field(default='', max_length=32)
    business_address: str = Field(default='', max_length=500)
    business_phone: str = Field(default='', max_length=64)
    quote_terms: str = Field(default='', max_length=4000)
    quote_valid_days: int = Field(default=30, ge=1, le=365)
    allow_deposit: bool = True
    deposit_percent: int = Field(default=50, ge=0, le=100)
    invoice_payment_terms_days: int = Field(default=7, ge=0, le=120)


class AskBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=1000)


@router.post("/owner/ask")
async def owner_ask_route(body: AskBody, user: dict = Depends(owner_auth.current_user)):
    """Read-only questions about the owner's own business. No tools, nothing is sent or changed."""
    tenant = await tenants.get_by_id(user["tenant_id"])
    try:
        return {"answer": await owner_ask.ask(tenant, body.question)}
    except llm.LLMNotConfigured:
        raise HTTPException(503, "Ask is not available right now")


@router.get("/owner/business")
async def owner_business(user: dict = Depends(owner_auth.current_user)):
    row = await db.pool().fetchrow(
        'SELECT name,gst_number,nzbn,business_address,business_phone,quote_terms,quote_valid_days,'
        'allow_deposit,deposit_percent,invoice_payment_terms_days '
        'FROM tenants WHERE id=$1', user["tenant_id"])
    return dict(row)


@router.put("/owner/business")
async def owner_business_update(body: BusinessDetails, user: dict = Depends(owner_auth.current_user)):
    """The details every quotation prints: who issued it, their GST number, and how long it holds."""
    owner_auth.require_role(user, "editor")
    row = await db.pool().fetchrow(
        'UPDATE tenants SET name=$2, gst_number=$3, nzbn=$4, business_address=$5, business_phone=$6, '
        'quote_terms=$7, quote_valid_days=$8, allow_deposit=$9, deposit_percent=$10, '
        'invoice_payment_terms_days=$11 WHERE id=$1 '
        'RETURNING name,gst_number,nzbn,business_address,business_phone,quote_terms,quote_valid_days,'
        'allow_deposit,deposit_percent,invoice_payment_terms_days',
        user["tenant_id"], body.name.strip(), body.gst_number.strip(), body.nzbn.strip(),
        body.business_address.strip(), body.business_phone.strip(), body.quote_terms.strip(),
        body.quote_valid_days, body.allow_deposit, body.deposit_percent,
        body.invoice_payment_terms_days)
    return dict(row)


@router.get("/owner/payment-settings")
async def owner_payment_settings(user: dict = Depends(owner_auth.current_user)):
    """How this business asks to be paid, and what money is in flight. Processor-free by design."""
    tenant = await db.pool().fetchrow(
        "SELECT payment_instructions, payment_url FROM tenants WHERE id=$1", user["tenant_id"])
    return {
        "instructions": (tenant["payment_instructions"] if tenant else "") or "",
        "url": (tenant["payment_url"] if tenant else "") or "",
        "summary": await quote_payments.summary(user["tenant_id"]),
    }


@router.put("/owner/payment-settings")
async def owner_set_payment_settings(
    body: PaymentSettings, user: dict = Depends(owner_auth.current_user)
):
    owner_auth.require_role(user, "owner")
    url = body.url.strip()
    if url and not url.lower().startswith(("http://", "https://")):
        raise HTTPException(422, "The payment link must start with http:// or https://")
    await db.pool().execute(
        "UPDATE tenants SET payment_instructions=$2, payment_url=$3 WHERE id=$1",
        user["tenant_id"], body.instructions.strip()[:2000], url[:500])
    return {"ok": True}


@router.post("/owner/crm/quotations/{quote_id}/payment")
async def owner_quote_payment(
    quote_id: str, body: QuotePaymentAction, user: dict = Depends(owner_auth.current_user)
):
    """Confirm the money arrived (the only path to paid) or waive it."""
    owner_auth.require_role(user, "owner")
    if body.action not in ("confirm", "waive"):
        raise HTTPException(422, "action must be confirm or waive")
    row = await db.pool().fetchrow(
        "SELECT * FROM quotations WHERE tenant_id=$1 AND id=$2::uuid",
        user["tenant_id"], quote_id)
    if not row:
        raise HTTPException(404, "Quotation not found")
    quote = quotations.view(row)
    result = await quote_payments.confirm(
        quote, by=user.get("email") or "owner", waive=body.action == "waive")
    if not result.get("ok"):
        raise HTTPException(409, result.get("reason") or "That quotation cannot be updated")
    return result


@router.get("/owner/contacts")
async def owner_contacts(
    limit: int = 50, q: str = "", tag: str = "", assigned: str = "",
    cf_key: str = "", cf_value: str = "",
    user: dict = Depends(owner_auth.current_user)
):
    """One row per customer, not per enquiry — the list behind the unified timeline.

    Covers the competitor-gap item C: GoHighLevel's real moat is a single Conversations inbox, and
    Concierge already merges the channels at the case level (casetimeline). This exposes it.
    """
    cf_val = ""
    if cf_key.strip():
        from .. import custom_fields
        cf_val = await custom_fields.filter_value(user["tenant_id"], cf_key.strip(), cf_value)
    rows = await db.pool().fetch(
        """
        SELECT c.case_key, c.display_name, c.company, c.primary_phone, c.primary_email,
               c.assigned_to, c.company_id, c.tags, c.custom,
               (SELECT u.email FROM tenant_users u WHERE u.id = c.assigned_to) AS assignee_email,
               (SELECT co.name FROM companies co WHERE co.id = c.company_id) AS company_name,
               c.automation_paused, c.takeover_at, c.updated_at,
               (SELECT count(*) FROM case_events e WHERE e.case_id = c.id) AS event_count,
               (SELECT string_agg(DISTINCT e.channel, ',') FROM case_events e
                 WHERE e.case_id = c.id) AS channels,
               (SELECT max(e.occurred_at) FROM case_events e WHERE e.case_id = c.id) AS last_at
        FROM customer_cases c
        WHERE c.tenant_id = $1
          AND ($2 = '' OR c.display_name ILIKE '%' || $2 || '%'
               OR c.primary_phone LIKE '%' || $2 || '%'
               OR c.primary_email ILIKE '%' || $2 || '%')
          AND ($4 = '' OR $4 = ANY(c.tags))
          AND ($5 = '' OR ($5 = 'none' AND c.assigned_to IS NULL) OR c.assigned_to::text = $5)
          AND ($6 = '' OR c.custom->>$6 = $7)
        -- Postgres will not accept a select alias inside an expression here: ORDER BY last_at
        -- works, ORDER BY COALESCE(last_at, ...) does not, and it failed at prepare time with
        -- "column last_at does not exist". Repeat the subquery instead; it is one index hit.
        ORDER BY COALESCE((SELECT max(e.occurred_at) FROM case_events e WHERE e.case_id = c.id),
                          c.updated_at) DESC
        LIMIT $3
        """,
        user["tenant_id"], q.strip(), max(1, min(limit, 200)), _clean_tag(tag), assigned.strip(),
        cf_key.strip(), cf_val,
    )
    contacts = []
    for row in rows:
        item = dict(row)
        if isinstance(item.get("custom"), str):
            item["custom"] = json.loads(item["custom"])
        channels = [c for c in (item.pop("channels", "") or "").split(",") if c]
        item["channels"] = sorted(channels)
        item["label"] = casetimeline.contact_label(item)
        item["last_at"] = item["last_at"].isoformat() if item.get("last_at") else None
        item["updated_at"] = item["updated_at"].isoformat() if item.get("updated_at") else None
        item["takeover_at"] = item["takeover_at"].isoformat() if item.get("takeover_at") else None
        contacts.append(item)
    return {"contacts": contacts, "count": len(contacts)}


def _clean_tag(tag: str) -> str:
    return " ".join((tag or "").strip().lower().split())[:40]


class BulkTags(BaseModel):
    case_keys: list[str] = Field(min_length=1, max_length=200)
    add: list[str] = Field(default_factory=list, max_length=10)
    remove: list[str] = Field(default_factory=list, max_length=10)


@router.post("/owner/contacts/bulk-tags")
async def owner_contacts_bulk_tags(body: BulkTags, user: dict = Depends(owner_auth.current_user)):
    """Add and/or remove tags on a batch of people (GoHighLevel's bulk tag action)."""
    owner_auth.require_role(user, "editor")
    add = sorted({t for t in map(_clean_tag, body.add) if t})
    remove = sorted({t for t in map(_clean_tag, body.remove) if t})
    if not add and not remove:
        raise HTTPException(400, "Give at least one tag to add or remove")
    keys = [k.strip().lower()[:200] for k in body.case_keys if k.strip()]
    rows = await db.pool().fetch(
        """UPDATE customer_cases SET updated_at=now(),
               tags = (SELECT COALESCE(array_agg(DISTINCT t ORDER BY t), '{}')
                       FROM unnest(tags || $3::text[]) t WHERE NOT (t = ANY($4::text[])))
           WHERE tenant_id=$1 AND case_key = ANY($2::text[]) RETURNING case_key""",
        user["tenant_id"], keys, add, remove)
    return {"updated": len(rows)}


@router.get("/owner/contacts/tags")
async def owner_contact_tags(user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch(
        "SELECT t AS tag, count(*) AS n FROM customer_cases, unnest(tags) t WHERE tenant_id=$1 GROUP BY t ORDER BY t",
        user["tenant_id"])
    return {"tags": [{"tag": r["tag"], "count": r["n"]} for r in rows]}


class StarIn(BaseModel):
    item_key: str = Field(min_length=3, max_length=200)
    starred: bool = True


@router.get("/owner/starred")
async def owner_starred(user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch("SELECT item_key FROM starred_items WHERE tenant_id=$1", user["tenant_id"])
    return {"keys": [r["item_key"] for r in rows]}


@router.put("/owner/starred")
async def owner_star(body: StarIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if body.starred:
        await db.pool().execute(
            "INSERT INTO starred_items(tenant_id,item_key) VALUES($1,$2) ON CONFLICT DO NOTHING",
            user["tenant_id"], body.item_key)
    else:
        await db.pool().execute("DELETE FROM starred_items WHERE tenant_id=$1 AND item_key=$2",
                                user["tenant_id"], body.item_key)
    return {"ok": True}


class SavedViewIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    filters: dict = Field(default_factory=dict)


@router.get("/owner/saved-views")
async def owner_saved_views(scope: str = "contacts", user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch(
        "SELECT id::text, name, filters FROM saved_views WHERE tenant_id=$1 AND scope=$2 ORDER BY name",
        user["tenant_id"], scope)
    import json as _json
    return {"views": [{"id": r["id"], "name": r["name"],
                       "filters": _json.loads(r["filters"]) if isinstance(r["filters"], str) else dict(r["filters"])} for r in rows]}


@router.post("/owner/saved-views")
async def owner_save_view(body: SavedViewIn, scope: str = "contacts", user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if scope not in ("contacts", "inbox"):
        raise HTTPException(400, "Unknown list")
    import json as _json
    allowed = {k: str(v)[:100] for k, v in body.filters.items() if k in ("q", "tag", "assigned", "channel", "starred", "unread") and v not in (None, "", False)}
    await db.pool().execute(
        """INSERT INTO saved_views(tenant_id, scope, name, filters) VALUES($1,$2,$3,$4::jsonb)
           ON CONFLICT (tenant_id, scope, name) DO UPDATE SET filters=EXCLUDED.filters""",
        user["tenant_id"], scope, body.name.strip(), _json.dumps(allowed))
    return {"ok": True}


@router.delete("/owner/saved-views/{view_id}")
async def owner_delete_view(view_id: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    try:
        await db.pool().execute("DELETE FROM saved_views WHERE id=$1::uuid AND tenant_id=$2", view_id, user["tenant_id"])
    except Exception:
        raise HTTPException(404, "View not found")
    return {"ok": True}


class AddressIn(BaseModel):
    kind: Literal["phone", "email"]
    value: str = Field(min_length=1, max_length=200)
    label: str = Field(default="", max_length=60)


class ImportIn(BaseModel):
    format: Literal["csv", "json"] = "csv"
    data: str = Field(default="", max_length=2_000_000)
    contacts: list[dict] = Field(default_factory=list)


class WebhookIn(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    secret: str = Field(min_length=16, max_length=200)


async def _case_id_for(user: dict, case_key: str):
    row = await db.pool().fetchrow(
        "SELECT id FROM customer_cases WHERE tenant_id=$1 AND case_key=$2",
        user["tenant_id"], case_key)
    if not row:
        raise HTTPException(404, "Customer not found")
    return row["id"]


@router.get("/owner/contacts/{case_key}/addresses")
async def owner_addresses(case_key: str, user: dict = Depends(owner_auth.current_user)):
    case_id = await _case_id_for(user, case_key)
    return {"addresses": await casetimeline.list_addresses(user["tenant_id"], case_id)}


@router.post("/owner/contacts/{case_key}/addresses", status_code=201)
async def owner_add_address(case_key: str, body: AddressIn,
                            user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    case_id = await _case_id_for(user, case_key)
    try:
        tenant = await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"])
        address = await casetimeline.add_address(
            user["tenant_id"], case_id, kind=body.kind, value=body.value, label=body.label,
            default_cc=casetimeline.tenant_country_code(dict(tenant) if tenant else None))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return address


@router.delete("/owner/contacts/{case_key}/addresses/{address_id}")
async def owner_remove_address(case_key: str, address_id: int,
                               user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    case_id = await _case_id_for(user, case_key)
    try:
        removed = await casetimeline.remove_address(user["tenant_id"], case_id, address_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not removed:
        raise HTTPException(404, "Address not found")
    return {"removed": True}


@router.get("/owner/export/contacts")
async def owner_export_contacts(format: Literal["json", "csv"] = "json",
                                crm: Literal["hubspot", "salesforce", "pipedrive", "zoho", "xero", "jobber", "servicem8"] | None = None,
                                user: dict = Depends(owner_auth.current_user)):
    """Take your customer list with you: JSON for a CRM importer, CSV for a spreadsheet.

    This is the promise that nobody is locked in. It is a plain GET so it also works from a
    browser address bar, with the session cookie.
    """
    contacts = await portability.export_contacts(user["tenant_id"])
    if format == "csv":
        body = portability.to_crm_csv(contacts, crm) if crm else portability.to_csv(contacts)
        return Response(content=body, media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="customers{"-" + crm if crm else ""}.csv"'})
    return {"contacts": contacts, "count": len(contacts)}


@router.post("/owner/import/contacts")
async def owner_import_contacts(body: ImportIn, user: dict = Depends(owner_auth.current_user)):
    """Bring your existing customer list in. Safe to run twice: matches on any known address."""
    owner_auth.require_role(user, "editor")
    if body.format == "csv":
        rows = portability.parse_import(body.data)
    else:
        rows = [{"name": c.get("name") or c.get("display_name") or "",
                 "phone": c.get("phone") or c.get("primary_phone") or "",
                 "email": c.get("email") or c.get("primary_email") or "",
                 "extra": c.get("extra") or "", "company": c.get("company") or ""} for c in body.contacts]
    if not rows:
        raise HTTPException(400, "Nothing to import: no rows found")
    tenant = await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"])
    result = await portability.import_contacts(
        user["tenant_id"], rows,
        default_cc=casetimeline.tenant_country_code(dict(tenant) if tenant else None))
    return result


@router.get("/owner/webhooks")
async def owner_get_webhook(user: dict = Depends(owner_auth.current_user)):
    """Where new customers are pushed, if this business runs its own CRM."""
    return {"webhook": await portability.get_webhook(user["tenant_id"])}


@router.post("/owner/webhooks")
async def owner_set_webhook(body: WebhookIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    url = body.url.strip()
    try:
        await public_fetch.validate_webhook_url(url)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return await portability.set_webhook(user["tenant_id"], url, body.secret)


@router.delete("/owner/webhooks")
async def owner_delete_webhook(user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    await portability.delete_webhook(user["tenant_id"])
    return {"removed": True}


@router.post("/owner/webhooks/deliver")
async def owner_deliver_webhook(user: dict = Depends(owner_auth.current_user)):
    """Retry anything queued, for when their endpoint was down."""
    owner_auth.require_role(user, "owner")
    return await portability.deliver_pending(user["tenant_id"])


@router.get("/owner/webhooks/events")
async def owner_webhook_events(limit: int = 30, user: dict = Depends(owner_auth.current_user)):
    """Recent outbound webhook delivery attempts and errors."""
    owner_auth.require_role(user, "owner")
    rows = await db.pool().fetch(
        "SELECT id, event, attempts, delivered_at, last_error, created_at "
        "FROM webhook_events WHERE tenant_id=$1 ORDER BY created_at DESC LIMIT $2",
        user["tenant_id"], min(max(limit, 1), 100),
    )
    return {"events": [{
        "id": str(r["id"]), "event": r["event"], "attempts": r["attempts"],
        "status": "delivered" if r["delivered_at"] else ("failed" if r["last_error"] else "pending"),
        "delivered_at": r["delivered_at"].isoformat() if r["delivered_at"] else None,
        "last_error": r["last_error"] or "",
        "created_at": r["created_at"].isoformat() if r["created_at"] else None,
    } for r in rows]}


@router.post("/owner/webhooks/test")
async def owner_test_webhook(user: dict = Depends(owner_auth.current_user)):
    """Emit a synthetic ping event and attempt immediate delivery."""
    owner_auth.require_role(user, "owner")
    await portability.emit(user["tenant_id"], "webhook.test", {"ping": True, "tenant": user["slug"]})
    return await portability.deliver_pending(user["tenant_id"])


@router.get("/owner/contacts/{case_key}/timeline")
async def owner_contact_timeline(
    case_key: str, limit: int = 200, user: dict = Depends(owner_auth.current_user)
):
    """Everything that ever happened with one customer, newest first, across every channel."""
    case = await db.pool().fetchrow(
        "SELECT * FROM customer_cases WHERE tenant_id=$1 AND case_key=$2",
        user["tenant_id"], case_key,
    )
    if not case:
        raise HTTPException(404, "Contact not found")
    events = await casetimeline.timeline(user["tenant_id"], case_key, limit=limit)
    leads = await db.pool().fetch(
        "SELECT id, status, channel, message, notes, score, score_label, created_at FROM leads "
        "WHERE tenant_id=$1 AND case_id=$2 ORDER BY created_at DESC LIMIT 50",
        user["tenant_id"], case["id"],
    )
    lead_ids = [row["id"] for row in leads]
    appointments = await db.pool().fetch(
        "SELECT id, starts_at, ends_at, status, name FROM appointments "
        "WHERE tenant_id=$1 AND lead_id = ANY($2::uuid[]) ORDER BY starts_at DESC LIMIT 50",
        user["tenant_id"], lead_ids,
    ) if lead_ids else []
    summary = casetimeline.summarise(events)
    return {
        "case_id": str(case["id"]),
        "case_key": case_key,
        "label": casetimeline.contact_label(dict(case)),
        "phone": case["primary_phone"],
        "email": case["primary_email"],
        "primary_phone": case["primary_phone"],
        "primary_email": case["primary_email"],
        "company": case.get("company") or "",
        "assigned_to": str(case["assigned_to"]) if case.get("assigned_to") else "",
        "company_id": str(case["company_id"]) if case.get("company_id") else "",
        "automation_paused": bool(case["automation_paused"]),
        "takeover_at": case["takeover_at"].isoformat() if case["takeover_at"] else None,
        **summary,
        "events": [
            {
                "channel": e["channel"],
                "channel_label": casetimeline.CHANNEL_LABELS.get(e["channel"], e["channel"].title()),
                "direction": e["direction"],
                "body": e["body"],
                "occurred_at": e["occurred_at"].isoformat() if e["occurred_at"] else None,
                "answered_at": e["answered_at"].isoformat() if e["answered_at"] else None,
            }
            for e in events
        ],
        "enquiries": [
            {"id": str(row["id"]), "status": row["status"], "channel": row["channel"],
             "message": row["message"], "notes": row.get("notes") or "",
             "score": row.get("score"), "score_label": row.get("score_label") or "",
             "created_at": row["created_at"].isoformat() if row["created_at"] else None}
            for row in leads
        ],
        "appointments": [
            {**({"id": str(row["id"])} if row.get("id") else {}),
             "starts_at": row["starts_at"].isoformat() if row["starts_at"] else None,
             **({"ends_at": row["ends_at"].isoformat()} if row.get("ends_at") else {}),
             "status": row["status"], "name": row["name"]}
            for row in appointments
        ],
    }


@router.put("/owner/contacts/{case_key}/takeover")
async def owner_contact_takeover(
    case_key: str, body: ContactTakeover, user: dict = Depends(owner_auth.current_user)
):
    """Pause or resume the assistant for one customer, from the unified timeline.

    Same store as the enquiry-level takeover, so the two screens can never disagree about who is
    handling the customer.
    """
    owner_auth.require_role(user, "editor")
    if body.paused and not body.reason.strip():
        raise HTTPException(422, "Say why you are taking over; it is recorded for the customer's history")
    changed = await casetimeline.set_takeover(
        user["tenant_id"], case_key=case_key, paused=body.paused,
        by=f"{user.get('email') or user.get('role') or 'owner'}: {body.reason}".strip(": "),
    )
    if not changed:
        raise HTTPException(404, "Contact not found")
    return {"paused": body.paused, "case_key": case_key}


@router.post("/owner/crm/leads/{lead_id}/takeover")
async def owner_lead_takeover(
    lead_id: str, body: CaseTakeoverRequest, user: dict = Depends(owner_auth.current_user)
):
    """Take over, or hand back, one customer.

    Pausing stops the assistant replying to that person on every channel, which is what an owner
    needs the moment they start answering themselves. Requires editor role (viewers are read-only).
    """
    owner_auth.require_role(user, "editor")
    lead = await db.pool().fetchrow(
        "SELECT case_id FROM leads WHERE tenant_id=$1 AND id=$2::uuid", user["tenant_id"], lead_id)
    if not lead:
        raise HTTPException(404, "Enquiry not found")
    if not lead["case_id"]:
        raise HTTPException(409, "This enquiry has no conversation history to take over yet")

    case = await db.pool().fetchrow(
        "SELECT case_key FROM customer_cases WHERE tenant_id=$1 AND id=$2",
        user["tenant_id"], lead["case_id"])
    if not case:
        raise HTTPException(404, "Customer case not found")

    changed = await casetimeline.set_takeover(
        user["tenant_id"], case_key=case["case_key"], paused=body.paused,
        by=str(user.get("email") or user.get("id") or "owner"),
    )
    return {"lead_id": lead_id, "automation_paused": bool(body.paused), "updated": changed}
