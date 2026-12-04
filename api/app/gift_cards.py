"""Gift cards: the owner issues a code with a balance, optionally emails it, and draws it down when it is used.

This is a ledger, not a payment processor: nothing is charged here and no money moves. Every change is a ledger row, the balance can
never go below zero (checked in the same statement that changes it, so two redemptions at once cannot overspend), void and expired
cards cannot be used, and codes are unguessable and unique per business. Email goes through the outbox only.
"""
import secrets
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, outbox, owner_auth
from .contact import is_email

router = APIRouter(prefix="/owner/gift-cards", tags=["gift-cards"])
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"        # no 0/O/1/I to avoid misreading a card


def new_code() -> str:
    c = "".join(secrets.choice(ALPHABET) for _ in range(12))
    return f"{c[:4]}-{c[4:8]}-{c[8:]}"


class CardIn(BaseModel):
    amount_cents: int = Field(gt=0, le=10_000_00)
    recipient_name: str = Field(default="", max_length=100)
    recipient_email: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=300)
    expires_on: date | None = None
    send_email: bool = False


class UseIn(BaseModel):
    amount_cents: int = Field(gt=0, le=10_000_00)
    reason: str = Field(default="", max_length=200)


def _view(r) -> dict:
    return {"id": str(r["id"]), "code": r["code"], "initial_cents": r["initial_cents"], "balance_cents": r["balance_cents"], "currency": r["currency"],
            "recipient_name": r["recipient_name"], "recipient_email": r["recipient_email"], "status": r["status"],
            "expires_on": r["expires_on"].isoformat() if r["expires_on"] else None, "note": r["note"]}


def usable(r) -> str:
    """'' when usable, else the reason."""
    if r["status"] != "active":
        return "This gift card has been voided"
    if r["expires_on"] and r["expires_on"] < date.today():
        return "This gift card has expired"
    if r["balance_cents"] <= 0:
        return "This gift card has no balance left"
    return ""


async def _own(user, cid):
    try:
        r = await db.pool().fetchrow("SELECT * FROM gift_cards WHERE id=$1::uuid AND tenant_id=$2", cid, user["tenant_id"])
    except Exception:
        r = None
    if not r:
        raise HTTPException(404, "Gift card not found")
    return r


@router.get("")
async def list_cards(user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch("SELECT * FROM gift_cards WHERE tenant_id=$1 ORDER BY created_at DESC LIMIT 200", user["tenant_id"])
    return {"cards": [_view(r) for r in rows]}


@router.post("")
async def issue(body: CardIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    if body.send_email and not is_email(body.recipient_email):
        raise HTTPException(400, "Add a valid recipient email to email the card")
    if body.expires_on and body.expires_on <= date.today():
        raise HTTPException(400, "The expiry date must be in the future")
    tenant = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"]))
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            r = await conn.fetchrow(
                "INSERT INTO gift_cards(tenant_id,code,initial_cents,balance_cents,recipient_name,recipient_email,note,expires_on) "
                "VALUES($1,$2,$3,$3,$4,$5,$6,$7) RETURNING *",
                user["tenant_id"], new_code(), body.amount_cents, body.recipient_name.strip(), body.recipient_email.strip().lower(), body.note.strip(), body.expires_on)
            await conn.execute("INSERT INTO gift_card_ledger(tenant_id,card_id,change_cents,reason,created_by) VALUES($1,$2,$3,'issued',$4)",
                               user["tenant_id"], r["id"], body.amount_cents, user.get("email") or "owner")
    if body.send_email:
        first = (body.recipient_name.split() or ["there"])[0]
        await outbox.enqueue(user["tenant_id"], "gift_card", "email", r["recipient_email"],
                             f"Hi {first},\n\nYou have a gift card from {tenant['name']} worth {r['initial_cents'] / 100:,.2f} {r['currency']}.\nCode: {r['code']}\n"
                             f"{('Message: ' + r['note']) if r['note'] else ''}\n{('Valid until ' + r['expires_on'].strftime('%d %B %Y')) if r['expires_on'] else ''}\n"
                             "Quote this code when you book or pay.\n", subject=f"A gift card from {tenant['name']}", dedupe_key=f"giftcard:{r['id']}:email")
    return _view(r)


@router.post("/{cid}/use")
async def use(cid: str, body: UseIn, user: dict = Depends(owner_auth.current_user)):
    """Draw down the card by the amount used. Refuses to go below zero, or to use a void/expired card."""
    owner_auth.require_role(user, "editor")
    r = await _own(user, cid)
    why = usable(r)
    if why:
        raise HTTPException(409, why)
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "UPDATE gift_cards SET balance_cents=balance_cents-$3 WHERE id=$1 AND tenant_id=$2 AND status='active' AND balance_cents>=$3 RETURNING *",
                r["id"], user["tenant_id"], body.amount_cents)
            if not row:
                raise HTTPException(409, f"Only {r['balance_cents'] / 100:,.2f} is left on this card")
            await conn.execute("INSERT INTO gift_card_ledger(tenant_id,card_id,change_cents,reason,created_by) VALUES($1,$2,$3,$4,$5)",
                               user["tenant_id"], r["id"], -body.amount_cents, body.reason.strip() or "used", user.get("email") or "owner")
    return _view(row)


@router.post("/{cid}/void")
async def void(cid: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    r = await _own(user, cid)
    await db.pool().execute("UPDATE gift_cards SET status='void' WHERE id=$1", r["id"])
    await db.pool().execute("INSERT INTO gift_card_ledger(tenant_id,card_id,change_cents,reason,created_by) VALUES($1,$2,0,'voided',$3)",
                            user["tenant_id"], r["id"], user.get("email") or "owner")
    return {"ok": True}


@router.get("/{cid}/ledger")
async def ledger(cid: str, user: dict = Depends(owner_auth.current_user)):
    r = await _own(user, cid)
    rows = await db.pool().fetch("SELECT change_cents,reason,created_by,created_at FROM gift_card_ledger WHERE card_id=$1 ORDER BY id", r["id"])
    return {"entries": [{"change_cents": x["change_cents"], "reason": x["reason"], "by": x["created_by"], "at": x["created_at"].isoformat()} for x in rows]}
