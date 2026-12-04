"""Call tracking: attribute calls and the enquiries they create to the number dialled.

Works only on numbers the business already owns (rows in phone_numbers). It never buys or provisions a number.
Owner labels a number with its marketing source; an inbound call stamps the lead's utm with that label.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import db, owner_auth

router = APIRouter(prefix="/owner/call-tracking", tags=["call-tracking"])


async def source_utm(tenant_id, to_number: str) -> dict:
    """utm stamp for a lead created by a call to `to_number` (empty when the number is unlabelled)."""
    label = await db.pool().fetchval(
        "SELECT source_label FROM phone_numbers WHERE e164=$1 AND tenant_id=$2", to_number, tenant_id)
    return {"call_number": to_number, "call_source": label} if label else {"call_number": to_number}


class LabelIn(BaseModel):
    label: str = Field(max_length=60)


@router.get("")
async def report(days: int = Query(30, ge=1, le=365), user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch(
        """SELECT p.e164, p.source_label, p.enabled,
                  (SELECT count(*) FROM phone_calls c WHERE c.tenant_id=p.tenant_id AND c.to_number=p.e164
                    AND c.started_at >= now() - make_interval(days => $2)) AS calls,
                  (SELECT count(*) FROM leads l WHERE l.tenant_id=p.tenant_id AND l.channel='phone'
                    AND l.utm->>'call_number'=p.e164 AND l.created_at >= now() - make_interval(days => $2)) AS leads
           FROM phone_numbers p WHERE p.tenant_id=$1 ORDER BY p.created_at""",
        user["tenant_id"], days)
    return {"days": days, "numbers": [
        {"number": r["e164"], "label": r["source_label"], "enabled": r["enabled"], "calls": r["calls"], "leads": r["leads"]}
        for r in rows]}


@router.put("/{number}")
async def set_label(number: str, body: LabelIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    ok = await db.pool().fetchval(
        "UPDATE phone_numbers SET source_label=$3 WHERE e164=$1 AND tenant_id=$2 RETURNING true",
        number if number.startswith("+") else "+" + number.strip(), user["tenant_id"], body.label.strip())
    if not ok:
        raise HTTPException(404, "That is not one of your numbers")
    return {"ok": True}


class DeliveryIn(BaseModel):
    delivery: str = Field(pattern=r"^(auto|email|sms)$")


@router.get("/voicemail/delivery")
async def get_voicemail_delivery(user: dict = Depends(owner_auth.current_user)):
    return {"delivery": await db.pool().fetchval("SELECT voicemail_delivery FROM tenants WHERE id=$1", user["tenant_id"])}


@router.put("/voicemail/delivery")
async def set_voicemail_delivery(body: DeliveryIn, user: dict = Depends(owner_auth.current_user)):
    """How the owner wants voicemail sent to them as words: auto (usual alert route), email, or text."""
    owner_auth.require_role(user, "owner")
    await db.pool().execute("UPDATE tenants SET voicemail_delivery=$2 WHERE id=$1", user["tenant_id"], body.delivery)
    return {"delivery": body.delivery}
