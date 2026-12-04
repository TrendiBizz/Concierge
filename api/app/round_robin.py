"""Round-robin lead assignment: each new lead goes to the next active, in-rotation editor/owner.

Off by default. Viewers and deactivated people are skipped. Never overrides a lead that already has an assignee.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import db, owner_auth

log = logging.getLogger(__name__)
router = APIRouter(prefix="/owner/round-robin", tags=["round-robin"])


async def assign(tenant: dict, lead: dict):
    """Give a new, unassigned lead the next person in rotation. Returns their user id or None."""
    if not lead.get("id") or lead.get("assigned_to"):
        return None
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            t = await conn.fetchrow("SELECT lead_round_robin, round_robin_last FROM tenants WHERE id=$1 FOR UPDATE", tenant["id"])
            if not t or not t["lead_round_robin"]:
                return None
            ids = [r["id"] for r in await conn.fetch(
                "SELECT id FROM tenant_users WHERE tenant_id=$1 AND active AND in_rotation AND role IN ('editor','owner') "
                "ORDER BY created_at, id", tenant["id"])]
            if not ids:
                return None
            nxt = ids[(ids.index(t["round_robin_last"]) + 1) % len(ids)] if t["round_robin_last"] in ids else ids[0]
            got = await conn.fetchval("UPDATE leads SET assigned_to=$2 WHERE id=$1 AND assigned_to IS NULL RETURNING case_id", lead["id"], nxt)
            await conn.execute("UPDATE tenants SET round_robin_last=$2 WHERE id=$1", tenant["id"], nxt)
            if got:
                await conn.execute("UPDATE customer_cases SET assigned_to=$2 WHERE id=$1 AND assigned_to IS NULL", got, nxt)
            return nxt


class EnabledIn(BaseModel):
    enabled: bool


class MemberIn(BaseModel):
    in_rotation: bool


@router.get("")
async def state(user: dict = Depends(owner_auth.current_user)):
    t = await db.pool().fetchrow("SELECT lead_round_robin FROM tenants WHERE id=$1", user["tenant_id"])
    rows = await db.pool().fetch(
        "SELECT id::text, email, role, active, in_rotation FROM tenant_users WHERE tenant_id=$1 ORDER BY created_at, id", user["tenant_id"])
    return {"enabled": t["lead_round_robin"], "members": [
        {**dict(r), "eligible": r["active"] and r["in_rotation"] and r["role"] in ("editor", "owner")} for r in rows]}


@router.put("")
async def set_enabled(body: EnabledIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    await db.pool().execute("UPDATE tenants SET lead_round_robin=$2 WHERE id=$1", user["tenant_id"], body.enabled)
    return {"enabled": body.enabled}


@router.put("/members/{user_id}")
async def set_member(user_id: str, body: MemberIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    try:
        ok = await db.pool().fetchval(
            "UPDATE tenant_users SET in_rotation=$3 WHERE id=$1::uuid AND tenant_id=$2 RETURNING true", user_id, user["tenant_id"], body.in_rotation)
    except Exception:
        ok = None
    if not ok:
        raise HTTPException(404, "That person is not on your team")
    return {"ok": True}
