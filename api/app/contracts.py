"""E-sign contracts: a standalone agreement the owner writes, sends by link, and the signer signs by typing their name.

Records who signed, when, from which IP and browser, and a SHA-256 of the exact text signed, so a later edit can be
detected. Only a draft can be edited; once sent the text is locked. A signed or voided contract can never be signed
again (idempotent), and the signer link is an unguessable token. Email goes through the outbox only (owner-initiated
document to the named signer; STOP/suppression rules still apply). No payment processor, no third-party e-sign service.
A typed-name signature is not suitable for documents the law requires on paper or witnessed (e.g. wills, some property
transfers); owners should check with their lawyer for those. This is a tool, not legal advice.
"""
import hashlib
import html
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from . import db, outbox, owner_auth
from .config import get_settings
from .contact import is_email

router = APIRouter(prefix="/owner/contracts", tags=["contracts"])
public_router = APIRouter(prefix="/contract", tags=["contracts"])
MAX_CONTRACTS = 500


class ContractIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=20, max_length=20000)
    signer_name: str = Field(min_length=1, max_length=120)
    signer_email: str = Field(default="", max_length=200)
    lead_id: str | None = None


def digest(title: str, body: str) -> str:
    return hashlib.sha256(f"{title}\n{body}".encode()).hexdigest()


def _fill(text: str, tenant: dict, signer: str) -> str:
    return (text.replace("{business}", tenant.get("name") or "").replace("{signer_name}", signer)
                .replace("{date}", datetime.now(timezone.utc).strftime("%d %B %Y")))


def _view(r) -> dict:
    d = {k: r[k] for k in ("title", "body", "signer_name", "signer_email", "status", "body_hash", "signed_name")}
    d.update(id=str(r["id"]), link=f"{get_settings().public_base_url.rstrip('/')}/contract/{r['public_token']}",
             sent_at=r["sent_at"].isoformat() if r["sent_at"] else None,
             signed_at=r["signed_at"].isoformat() if r["signed_at"] else None,
             created_at=r["created_at"].isoformat())
    return d


async def _row(user, cid):
    try:
        r = await db.pool().fetchrow("SELECT * FROM contracts WHERE id=$1::uuid AND tenant_id=$2", cid, user["tenant_id"])
    except Exception:
        r = None
    if not r:
        raise HTTPException(404, "Contract not found")
    return r


@router.get("")
async def list_contracts(user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch("SELECT * FROM contracts WHERE tenant_id=$1 ORDER BY created_at DESC LIMIT 200", user["tenant_id"])
    return {"contracts": [_view(r) for r in rows]}


@router.post("")
async def create_contract(body: ContractIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if body.signer_email and not is_email(body.signer_email):
        raise HTTPException(400, "That email address does not look right")
    if await db.pool().fetchval("SELECT count(*) FROM contracts WHERE tenant_id=$1", user["tenant_id"]) >= MAX_CONTRACTS:
        raise HTTPException(400, f"Up to {MAX_CONTRACTS} contracts per business")
    tenant = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"]))
    text = _fill(body.body.strip(), tenant, body.signer_name.strip())
    lead_id = None
    if body.lead_id:
        try:
            lead_id = await db.pool().fetchval("SELECT id FROM leads WHERE id=$1::uuid AND tenant_id=$2", body.lead_id, user["tenant_id"])
        except Exception:
            lead_id = None
        if not lead_id:
            raise HTTPException(404, "Lead not found")
    r = await db.pool().fetchrow(
        "INSERT INTO contracts(tenant_id,lead_id,title,body,body_hash,signer_name,signer_email,public_token) "
        "VALUES($1,$2,$3,$4,$5,$6,$7,$8) RETURNING *",
        user["tenant_id"], lead_id, body.title.strip(), text, digest(body.title.strip(), text), body.signer_name.strip(),
        body.signer_email.strip().lower(), secrets.token_urlsafe(24))
    return _view(r)


@router.put("/{cid}")
async def edit_contract(cid: str, body: ContractIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    r = await _row(user, cid)
    if r["status"] != "draft":
        raise HTTPException(409, "A sent contract is locked. Void it and make a new one.")
    tenant = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"]))
    text = _fill(body.body.strip(), tenant, body.signer_name.strip())
    r = await db.pool().fetchrow(
        "UPDATE contracts SET title=$3,body=$4,body_hash=$5,signer_name=$6,signer_email=$7 WHERE id=$1 AND tenant_id=$2 RETURNING *",
        r["id"], user["tenant_id"], body.title.strip(), text, digest(body.title.strip(), text), body.signer_name.strip(), body.signer_email.strip().lower())
    return _view(r)


@router.post("/{cid}/send")
async def send_contract(cid: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    r = await _row(user, cid)
    if r["status"] not in ("draft", "sent"):
        raise HTTPException(409, f"This contract is {r['status']}")
    if not is_email(r["signer_email"]):
        raise HTTPException(400, "Add the signer's email first, or copy the link and send it yourself")
    tenant = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", user["tenant_id"]))
    link = _view(r)["link"]
    queued = await outbox.enqueue(
        user["tenant_id"], "contract", "email", r["signer_email"],
        f"Hi {r['signer_name'].split(' ')[0]},\n\n{tenant['name']} has sent you \"{r['title']}\" to review and sign:\n{link}\n",
        subject=f"{tenant['name']}: please sign {r['title']}", dedupe_key=f"contract:{r['id']}:email")
    await db.pool().execute("UPDATE contracts SET status='sent', sent_at=COALESCE(sent_at, now()) WHERE id=$1", r["id"])
    return {"ok": True, "queued": bool(queued), "link": link}


@router.post("/{cid}/void")
async def void_contract(cid: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    r = await _row(user, cid)
    if r["status"] == "signed":
        raise HTTPException(409, "A signed contract cannot be voided")
    await db.pool().execute("UPDATE contracts SET status='void' WHERE id=$1", r["id"])
    return {"ok": True}


# ---- public signing page ----------------------------------------------------------------------------------

def _page(title: str, inner: str) -> HTMLResponse:
    return HTMLResponse(
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta name="robots" content="noindex"><title>{html.escape(title)}</title></head>'
        f'<body style="font-family:system-ui,sans-serif;max-width:720px;margin:0 auto;padding:24px 16px;color:#15191f">{inner}</body></html>')


async def _by_token(token: str):
    r = await db.pool().fetchrow("SELECT c.*, t.name AS business FROM contracts c JOIN tenants t ON t.id=c.tenant_id WHERE c.public_token=$1", token)
    if not r:
        raise HTTPException(404, "Contract not found")
    return r


@public_router.get("/{token}", response_class=HTMLResponse)
async def public_contract(token: str):
    r = await _by_token(token)
    if r["status"] == "draft":
        raise HTTPException(404, "Contract not found")          # not released yet
    head = f'<h1>{html.escape(r["title"])}</h1><p style="color:#555">From {html.escape(r["business"])} to {html.escape(r["signer_name"])}</p>'
    text = f'<div style="white-space:pre-wrap;border:1px solid #ddd;border-radius:8px;padding:16px;background:#fafafa">{html.escape(r["body"])}</div>'
    if r["status"] == "signed":
        return _page(r["title"], head + text + f'<p><b>Signed by {html.escape(r["signed_name"])} on {r["signed_at"].strftime("%d %B %Y %H:%M UTC")}.</b></p>'
                     f'<p style="color:#555;font-size:13px">Document fingerprint (SHA-256): {r["body_hash"]}</p>')
    if r["status"] == "void":
        return _page(r["title"], head + "<p><b>This contract was withdrawn and can no longer be signed.</b></p>")
    form = (f'<form method="post" action="/contract/{html.escape(token)}/sign" style="margin-top:20px">'
            f'<label>Type your full name to sign<br><input name="typed_name" required maxlength="120" style="font-size:18px;padding:8px;width:100%;box-sizing:border-box"></label>'
            f'<p><label><input type="checkbox" name="agree" value="yes" required> I have read this agreement and agree to be legally bound by it, '
            f'and I agree my typed name is my electronic signature.</label></p>'
            f'<button style="font-size:16px;padding:10px 20px">Sign</button></form>')
    return _page(r["title"], head + text + form)


@public_router.post("/{token}/sign", response_class=HTMLResponse)
async def sign(token: str, request: Request):
    from . import forms
    form = await forms.read_form(request)
    typed_name, agree = str(form.get("typed_name") or ""), str(form.get("agree") or "")
    r = await _by_token(token)
    if r["status"] == "signed":
        return await public_contract(token)                     # idempotent: second click changes nothing
    if r["status"] != "sent":
        raise HTTPException(409, "This contract cannot be signed")
    name = " ".join(typed_name.split())[:120]
    if len(name) < 2 or agree != "yes":
        raise HTTPException(400, "Type your full name and tick the box to sign")
    if digest(r["title"], r["body"]) != r["body_hash"]:
        raise HTTPException(409, "This contract changed after it was sent. Ask for a new one.")
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    ip = (fwd or (request.client.host if request.client else "unknown"))[:64]
    done = await db.pool().fetchval(
        "UPDATE contracts SET status='signed', signed_at=now(), signed_name=$2, signed_ip=$3, signed_ua=$4 "
        "WHERE id=$1 AND status='sent' RETURNING 1", r["id"], name, ip, request.headers.get("user-agent", "")[:300])
    if done:
        tenant = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", r["tenant_id"]))
        from . import owner_notifications
        await owner_notifications.queue(tenant, f"Contract signed: {r['title']}", f"{name} signed \"{r['title']}\".", f"contract:{r['id']}:signed")
    return await public_contract(token)
