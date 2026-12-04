"""Workflows v1: owner-defined "when X happens, after N minutes, do Y".

Triggers: lead_created, appointment_completed. Condition (optional): score_label in a list (leads only).
Actions (max 5): sms, email, task, owner_alert, each with delay_minutes (0..43200).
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


class Action(BaseModel):
    type: Literal["sms", "email", "task", "owner_alert"]
    text: str = Field(min_length=1, max_length=600)
    subject: str = Field(default="", max_length=150)
    delay_minutes: int = Field(default=0, ge=0, le=43200)


class WorkflowIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    trigger: Literal["lead_created", "appointment_completed"]
    score_labels: list[Literal["hot", "warm", "cold"]] = Field(default_factory=list, max_length=3)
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
    lead_id = subject["id"] if trigger == "lead_created" else subject.get("lead_id")
    appt_id = subject["id"] if trigger == "appointment_completed" else None
    kind = "workflow"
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
    row = await db.pool().fetchrow(
        "INSERT INTO workflows(tenant_id,name,trigger,conditions,actions) VALUES($1,$2,$3,$4::jsonb,$5::jsonb) RETURNING *",
        user["tenant_id"], body.name.strip(), body.trigger, json.dumps({"score_labels": body.score_labels}),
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
