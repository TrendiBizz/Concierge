"""Ready-made follow-up workflows per trade, one click to add. Same safety as any workflow: consent-gated, outbox-only, once per person.
Adding twice never duplicates (matched by name). Nothing is sent by adding; they run on future enquiries and completed visits."""
import json

from fastapi import APIRouter, Depends, HTTPException

from . import db, owner_auth
from .workflows import MAX_WORKFLOWS

router = APIRouter(prefix="/owner/workflow-templates", tags=["workflows"])

# trade -> what the first reply promises and what the job is called in the review ask
TRADES = {
    "builder": ("We will arrange a time to look at your project", "job"),
    "plumber": ("We will get back to you shortly to sort a time", "job"),
    "electrician": ("We will get back to you shortly to arrange a visit", "job"),
    "roofer": ("We will arrange a time to inspect the roof", "job"),
    "painter": ("We will arrange a time to measure up and quote", "job"),
    "landscaper": ("We will arrange a time to see the site", "job"),
    "cleaner": ("We will confirm availability and a price shortly", "clean"),
    "mechanic": ("We will confirm a time to look at your vehicle", "service"),
    "dentist": ("We will confirm your appointment shortly", "visit"),
    "beauty": ("We will confirm your appointment shortly", "visit"),
    "other": ("We will get back to you shortly", "visit"),
}


def build(trade: str) -> list[dict]:
    promise, noun = TRADES[trade]
    return [
        {"name": "Thank new enquiries", "trigger": "lead_created", "actions": [
            {"type": "sms", "delay_minutes": 2, "text": "Hi {first_name}, thanks for contacting {business}. " + promise + "."},
            {"type": "task", "delay_minutes": 60, "text": "Call {first_name} back if they have not heard from us yet"}]},
        {"name": "Ask for a review after the " + noun, "trigger": "appointment_completed", "actions": [
            {"type": "sms", "delay_minutes": 1440, "text": "Hi {first_name}, thanks for choosing {business}. If you were happy with the " + noun + ", a quick Google review would mean a lot to us."}]},
    ]


@router.get("")
async def list_templates(user: dict = Depends(owner_auth.current_user)):
    return {"trades": sorted(TRADES)}


@router.post("/{trade}")
async def apply(trade: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if trade not in TRADES:
        raise HTTPException(404, "Unknown trade")
    have = {r["name"] for r in await db.pool().fetch("SELECT name FROM workflows WHERE tenant_id=$1", user["tenant_id"])}
    count, added = len(have), []
    for wf in build(trade):
        if wf["name"] in have:
            continue
        if count >= MAX_WORKFLOWS:
            raise HTTPException(400, f"Up to {MAX_WORKFLOWS} workflows per business")
        await db.pool().execute(
            "INSERT INTO workflows(tenant_id,name,trigger,conditions,actions) VALUES($1,$2,$3,'{}'::jsonb,$4::jsonb)",
            user["tenant_id"], wf["name"], wf["trigger"], json.dumps(wf["actions"]))
        count += 1
        added.append(wf["name"])
    return {"added": added}
