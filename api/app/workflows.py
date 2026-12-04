"""Workflows: owner-defined "when X happens, after N minutes, do Y".

Triggers: lead_created, appointment_booked, appointment_completed, appointment_cancelled, appointment_no_show,
missed_call, quote_accepted, tag_added. Conditions (optional): score_labels (lead_created only), tag (tag_added only).
Actions (max 5): sms, email, task, owner_alert, whatsapp (text = template|variable|variable; opted-in people only), voicemail_drop (text = recording name; queued only, consent-gated), add_tag (immediate, never re-triggers workflows), each with delay_minutes (0..43200).
`draft` turns a plain-English description into a workflow for the owner to review; it never saves or sends.
Safety: customer messages only go to people with consent_contact, only through the outbox (so STOP,
suppression and sms_enabled rules apply), and every send is deduped per (workflow, subject, step), so a
replayed event never double-sends. A failing workflow never blocks the lead or booking that triggered it.
"""
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, outbox, owner_auth, tasks
from .automation import _first_name, _sms_target
from .contact import is_email

log = logging.getLogger("concierge.workflows")
router = APIRouter(prefix="/owner/workflows", tags=["workflows"])
MAX_WORKFLOWS, MAX_ACTIONS = 10, 5


TRIGGERS = ("lead_created", "appointment_booked", "appointment_completed", "appointment_cancelled",
            "appointment_no_show", "missed_call", "quote_accepted", "tag_added")
LEAD_TRIGGERS = ("lead_created", "missed_call")
APPT_TRIGGERS = tuple(t for t in TRIGGERS if t.startswith("appointment_"))


class Action(BaseModel):
    type: Literal["sms", "email", "task", "owner_alert", "add_tag", "voicemail_drop", "whatsapp"]
    text: str = Field(min_length=1, max_length=600)
    subject: str = Field(default="", max_length=150)
    delay_minutes: int = Field(default=0, ge=0, le=43200)


class WorkflowIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    trigger: Literal[TRIGGERS]
    score_labels: list[Literal["hot", "warm", "cold"]] = Field(default_factory=list, max_length=3)
    tag: str = Field(default="", max_length=40)
    actions: list[Action] = Field(min_length=1, max_length=MAX_ACTIONS)


def _fill(text: str, tenant: dict, who: dict) -> str:
    return (text.replace("{first_name}", _first_name(who.get("name") or ""))
                .replace("{business}", tenant.get("name") or ""))


async def run(tenant: dict, trigger: str, subject: dict) -> int:
    """Run every active workflow for this trigger against one lead/appointment. Returns actions queued."""
    queued = 0
    try:
        rows = await db.pool().fetch("SELECT * FROM workflows WHERE tenant_id=$1 AND trigger=$2 AND active", tenant["id"], trigger)
    except Exception:
        log.exception("workflow lookup failed")
        return 0
    for wf in rows:
        try:
            cond = json.loads(wf["conditions"]) if isinstance(wf["conditions"], str) else wf["conditions"]
            labels = cond.get("score_labels") or []
            if labels and subject.get("score_label") not in labels:
                continue
            if cond.get("tag") and cond["tag"] != subject.get("tag"):
                continue
            actions = json.loads(wf["actions"]) if isinstance(wf["actions"], str) else wf["actions"]
            for i, a in enumerate(actions):
                if await _do(tenant, wf, i, a, trigger, subject):
                    queued += 1
        except Exception:
            log.exception("workflow %s failed", wf["id"])
    return queued


async def _do(tenant: dict, wf, i: int, a: dict, trigger: str, subject: dict) -> bool:
    key = f"wf:{wf['id']}:{trigger}:{subject['id']}:{i}"
    send_at = datetime.now(timezone.utc) + timedelta(minutes=int(a.get("delay_minutes") or 0))
    text = _fill(a["text"], tenant, subject)
    lead_id = subject["id"] if trigger in LEAD_TRIGGERS else subject.get("lead_id")
    appt_id = subject["id"] if trigger in APPT_TRIGGERS else None
    kind = "workflow"
    if a["type"] == "add_tag":
        return await _add_tag(tenant, subject, text)
    if a["type"] == "whatsapp":
        return await _whatsapp(tenant, lead_id, text, key)
    if a["type"] == "voicemail_drop":
        return await _voicemail_drop(tenant, lead_id, text, key)
    if a["type"] == "sms":
        to = _sms_target(tenant, subject.get("phone") or "", bool(subject.get("consent_contact")))
        return bool(to) and await outbox.enqueue(tenant["id"], kind, "sms", to, f"{text} Reply STOP to opt out.",
                                                 send_at=send_at, dedupe_key=key + ":sms", lead_id=lead_id, appointment_id=appt_id)
    if a["type"] == "email":
        if not (subject.get("consent_contact") and is_email(subject.get("email") or "")):
            return False
        return await outbox.enqueue(tenant["id"], kind, "email", subject["email"], text,
                                    subject=_fill(a.get("subject") or f"A message from {tenant['name']}", tenant, subject),
                                    send_at=send_at, dedupe_key=key + ":email", lead_id=lead_id, appointment_id=appt_id)
    if a["type"] == "task":
        if await db.pool().fetchval("SELECT 1 FROM tasks WHERE tenant_id=$1 AND message_key=$2", tenant["id"], key):
            return False
        await tasks.create(tenant["id"], text, source="workflow", kind="manual", lead_id=lead_id, due_at=send_at, message_key=key)
        return True
    from . import owner_notifications
    await owner_notifications.queue(tenant, f"Workflow: {wf['name']}", text, key)
    return True


async def _add_tag(tenant: dict, subject: dict, tag: str) -> bool:
    """Tag the person's contact card. True only when the tag is new. Deliberately does not fire tag_added (no loops)."""
    from . import casetimeline
    tag = tag.strip().lower()[:40]
    case = {"id": subject["case_id"]} if subject.get("case_id") else await casetimeline.ensure_case(tenant["id"], phone=subject.get("phone") or "", email=subject.get("email") or "",
                                          name=subject.get("name") or "", default_cc=casetimeline.tenant_country_code(tenant), source="workflow")
    if not (tag and case):
        return False
    return bool(await db.pool().fetchval(
        "INSERT INTO contact_tags(tenant_id,case_id,tag) VALUES($1,$2,$3) ON CONFLICT DO NOTHING RETURNING 1", tenant["id"], case["id"], tag))


async def _voicemail_drop(tenant: dict, lead_id, recording_name: str, key: str) -> bool:
    """Queue a drop of the recording named in `text`. Same consent/opt-out/frequency gates as a manual drop; skips quietly if they fail."""
    from . import voicemail_drops
    if not lead_id or await db.pool().fetchval("SELECT 1 FROM voicemail_drops WHERE tenant_id=$1 AND source=$2", tenant["id"], key):
        return False
    rec = await db.pool().fetchval("SELECT id FROM voicemail_recordings WHERE tenant_id=$1 AND lower(name)=lower($2)", tenant["id"], recording_name.strip())
    if not rec:
        return False
    try:
        await voicemail_drops.queue(tenant, lead_id, rec, source=key)
        return True
    except HTTPException:
        return False


async def _whatsapp(tenant: dict, lead_id, spec: str, key: str) -> bool:
    """text = "template_name|variable1|variable2". Queued through the same opt-in/opt-out/frequency gates; skipped quietly if they fail."""
    from . import whatsapp_outbound
    name, *variables = [p.strip() for p in spec.split("|")]
    if not lead_id or not name:
        return False
    try:
        r = await whatsapp_outbound.queue(tenant, lead_id, name, "en", variables, source=key)
        return bool(r.get("queued"))
    except HTTPException:
        return False


async def fire_tag_added(tenant_id, case_id, tag: str) -> int:
    """Called when the owner tags a contact. Subject is the contact card, plus the newest consenting lead's consent."""
    tenant = await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", tenant_id)
    case = await db.pool().fetchrow("SELECT * FROM customer_cases WHERE id=$1 AND tenant_id=$2", case_id, tenant_id)
    if not (tenant and case):
        return 0
    lead = await db.pool().fetchrow(
        "SELECT id,consent_contact FROM leads WHERE tenant_id=$1 AND ((phone<>'' AND phone=$2) OR (email<>'' AND lower(email)=$3)) "
        "ORDER BY consent_contact DESC, created_at DESC LIMIT 1", tenant_id, case["primary_phone"], case["primary_email"])
    return await run(dict(tenant), "tag_added", {
        "id": f"{case['id']}:{tag}", "case_id": case["id"], "tag": tag, "name": case["display_name"], "phone": case["primary_phone"],
        "email": case["primary_email"], "lead_id": lead["id"] if lead else None,
        "consent_contact": bool(lead and lead["consent_contact"])})


async def fire_quote_accepted(tenant: dict, quote: dict) -> int:
    lead = await db.pool().fetchrow("SELECT * FROM leads WHERE id=$1 AND tenant_id=$2", quote.get("lead_id"), tenant["id"]) if quote.get("lead_id") else None
    c = quote.get("contact") or {}
    lead = dict(lead) if lead else {}
    return await run(tenant, "quote_accepted", {
        "id": quote["id"], "lead_id": lead.get("id"), "name": lead.get("name") or c.get("name") or "",
        "phone": lead.get("phone") or c.get("phone") or "", "email": lead.get("email") or c.get("email") or "",
        "consent_contact": bool(lead.get("consent_contact")), "score_label": lead.get("score_label")})


DRAFT_SYSTEM = (
    "You design one small business automation. Reply with ONLY a JSON object: "
    '{"name": str, "trigger": one of %s, "score_labels": [] or subset of hot/warm/cold (lead_created only), "tag": "" (tag_added only: the tag to match), '
    '"actions": [1-5 items {"type": sms|email|task|owner_alert|add_tag, "text": str, "subject": str (email only), "delay_minutes": int 0-43200}]}. '
    "Text may use {first_name} and {business}. For add_tag, text is the tag. Keep messages short, friendly, no promises of price, no links.") % ", ".join(TRIGGERS)


class DraftIn(BaseModel):
    description: str = Field(min_length=5, max_length=500)


@router.post("/draft")
async def draft(body: DraftIn, user: dict = Depends(owner_auth.current_user)):
    """AI assistant: describe what you want, get a workflow back to review. Nothing is saved or sent."""
    from . import llm
    try:
        msg = await llm.complete([{"role": "system", "content": DRAFT_SYSTEM},
                                  {"role": "user", "content": body.description}], temperature=0.2, max_tokens=700)
        raw = (getattr(msg, "content", "") or "").strip()
        raw = raw[raw.index("{"):raw.rindex("}") + 1]
        return {"draft": WorkflowIn(**json.loads(raw)).model_dump()}
    except Exception:
        log.warning("workflow draft failed", exc_info=True)
        raise HTTPException(502, "Could not draft that one. Try describing it differently, or build it by hand.")


def _view(r) -> dict:
    return {"id": str(r["id"]), "name": r["name"], "trigger": r["trigger"], "active": r["active"],
            "conditions": json.loads(r["conditions"]) if isinstance(r["conditions"], str) else r["conditions"],
            "actions": json.loads(r["actions"]) if isinstance(r["actions"], str) else r["actions"]}


@router.get("")
async def list_workflows(user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch("SELECT * FROM workflows WHERE tenant_id=$1 ORDER BY created_at DESC", user["tenant_id"])
    return {"workflows": [_view(r) for r in rows]}


@router.post("")
async def create_workflow(body: WorkflowIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if await db.pool().fetchval("SELECT count(*) FROM workflows WHERE tenant_id=$1", user["tenant_id"]) >= MAX_WORKFLOWS:
        raise HTTPException(400, f"Up to {MAX_WORKFLOWS} workflows per business")
    if body.score_labels and body.trigger != "lead_created":
        raise HTTPException(400, "Score conditions only apply to new leads")
    if body.tag and body.trigger != "tag_added":
        raise HTTPException(400, "A tag condition only applies to the tag added trigger")
    row = await db.pool().fetchrow(
        "INSERT INTO workflows(tenant_id,name,trigger,conditions,actions) VALUES($1,$2,$3,$4::jsonb,$5::jsonb) RETURNING *",
        user["tenant_id"], body.name.strip(), body.trigger, json.dumps({"score_labels": body.score_labels, "tag": body.tag.strip().lower()}),
        json.dumps([a.model_dump() for a in body.actions]))
    return _view(row)


async def _gone(user, wid, sql, *args):
    try:
        ok = await db.pool().fetchval(sql, wid, user["tenant_id"], *args)
    except Exception:
        ok = None
    if not ok:
        raise HTTPException(404, "Workflow not found")
    return {"ok": True}


@router.put("/{wid}/active")
async def set_active(wid: str, active: bool, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    return await _gone(user, wid, "UPDATE workflows SET active=$3 WHERE id=$1::uuid AND tenant_id=$2 RETURNING 1", active)


@router.delete("/{wid}")
async def delete_workflow(wid: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    return await _gone(user, wid, "DELETE FROM workflows WHERE id=$1::uuid AND tenant_id=$2 RETURNING 1")
