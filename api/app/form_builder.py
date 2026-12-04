"""Form builder: the owner defines fields; a public embeddable form turns each submission into a lead.

Spam-safe: hidden honeypot field (bots get a fake success and nothing is stored), per-IP and per-form
rate limits, strict field validation. Submissions go through enquiries.capture, so scoring, the owner
alert, workflows and the unified timeline all behave as for any other enquiry. Nothing is sent to the visitor.
"""
import hashlib
import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from . import db, enquiries, owner_auth
from .security import RateLimiter

router = APIRouter(prefix="/owner/forms", tags=["forms"])
public_router = APIRouter(tags=["forms"])

MAX_FORMS, MAX_FIELDS = 20, 20
HONEYPOT = "company_website"            # hidden from people; bots fill every input they see
ip_limiter = RateLimiter(5, 60)          # 5 submissions a minute per visitor address
form_limiter = RateLimiter(60, 3600)     # 60 an hour per form: a flood cannot bury the owner
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "content-type", "Access-Control-Max-Age": "86400"}


class Field_(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,29}$")
    label: str = Field(min_length=1, max_length=80)
    type: Literal["text", "email", "phone", "textarea", "select", "checkbox", "consent"]
    required: bool = False
    options: list[str] = Field(default_factory=list, max_length=20)


class FormIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    fields: list[Field_] = Field(min_length=1, max_length=MAX_FIELDS)
    success_message: str = Field(default="Thanks, we got your message and will be in touch.", max_length=300)


def _check_fields(fields: list[Field_]) -> None:
    keys = [f.key for f in fields]
    if len(set(keys)) != len(keys) or HONEYPOT in keys:
        raise HTTPException(400, "Each field needs its own key")
    if not any(f.type in ("email", "phone") for f in fields):
        raise HTTPException(400, "Add an email or phone field so you can reply")
    for f in fields:
        if f.type == "select" and not [o for o in f.options if o.strip()]:
            raise HTTPException(400, f"Field '{f.label}' needs options")


def _fields(r) -> list[dict]:
    return json.loads(r["fields"]) if isinstance(r["fields"], str) else r["fields"]


def _view(r) -> dict:
    return {"id": str(r["id"]), "name": r["name"], "fields": _fields(r), "success_message": r["success_message"],
            "active": r["active"], "submissions": r.get("submissions", 0) if hasattr(r, "get") else 0}


@router.get("")
async def list_forms(user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch(
        "SELECT f.*, (SELECT count(*) FROM leads l WHERE l.tenant_id=f.tenant_id AND l.channel='form' "
        "AND l.utm->>'form'=f.id::text) AS submissions FROM forms f WHERE f.tenant_id=$1 ORDER BY f.created_at DESC",
        user["tenant_id"])
    return {"forms": [{**_view(dict(r)), "submissions": r["submissions"]} for r in rows]}


@router.post("")
async def create_form(body: FormIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    _check_fields(body.fields)
    if await db.pool().fetchval("SELECT count(*) FROM forms WHERE tenant_id=$1", user["tenant_id"]) >= MAX_FORMS:
        raise HTTPException(400, f"Up to {MAX_FORMS} forms per business")
    row = await db.pool().fetchrow(
        "INSERT INTO forms(tenant_id,name,fields,success_message) VALUES($1,$2,$3::jsonb,$4) RETURNING *",
        user["tenant_id"], body.name.strip(), json.dumps([f.model_dump() for f in body.fields]), body.success_message.strip())
    return _view(dict(row))


async def _gone(user, fid, sql, *args):
    try:
        ok = await db.pool().fetchval(sql, fid, user["tenant_id"], *args)
    except Exception:
        ok = None
    if not ok:
        raise HTTPException(404, "Form not found")
    return {"ok": True}


@router.put("/{fid}/active")
async def set_active(fid: str, active: bool, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    return await _gone(user, fid, "UPDATE forms SET active=$3 WHERE id=$1::uuid AND tenant_id=$2 RETURNING 1", active)


@router.delete("/{fid}")
async def delete_form(fid: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    return await _gone(user, fid, "DELETE FROM forms WHERE id=$1::uuid AND tenant_id=$2 RETURNING 1")


# ---- public ----------------------------------------------------------------------------------------------

async def _public_form(fid: str):
    try:
        return await db.pool().fetchrow("SELECT * FROM forms WHERE id=$1::uuid AND active", fid)
    except Exception:  # not a uuid
        return None


def _ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return fwd or (request.client.host if request.client else "unknown")


@public_router.options("/api/v1/forms/{fid}/submit")
@public_router.options("/api/v1/forms/{fid}")
async def forms_options(fid: str):
    return Response(status_code=204, headers=CORS)


@public_router.get("/api/v1/forms/{fid}")
async def public_form(fid: str):
    row = await _public_form(fid)
    if row is None:
        return JSONResponse({"error": "not_found"}, status_code=404, headers=CORS)
    return JSONResponse({"id": str(row["id"]), "name": row["name"], "fields": _fields(row),
                         "honeypot": HONEYPOT}, headers={**CORS, "Cache-Control": "public, max-age=60"})


def _clean(fields: list[dict], data: dict) -> dict:
    """Validate against the owner's definition; unknown keys are dropped. Returns lead parts."""
    out = {"name": "", "email": "", "phone": "", "consent": False, "lines": []}
    for f in fields:
        raw = data.get(f["key"])
        val = ("yes" if raw is True else "" if raw in (None, False) else str(raw)).strip()[:2000]
        if f["required"] and not val:
            raise HTTPException(422, f"{f['label']} is required")
        if not val:
            continue
        if f["type"] == "email":
            if not EMAIL.match(val):
                raise HTTPException(422, f"{f['label']} must be an email address")
            out["email"] = val[:200]
        elif f["type"] == "phone":
            if len(re.sub(r"\D", "", val)) < 6:
                raise HTTPException(422, f"{f['label']} must be a phone number")
            out["phone"] = val[:40]
        elif f["type"] == "select" and val not in f["options"]:
            raise HTTPException(422, f"{f['label']} must be one of the choices")
        elif f["type"] == "consent":
            out["consent"] = raw is True or val.lower() in ("yes", "true", "on", "1")
            continue
        if f["key"] == "name" and f["type"] == "text":
            out["name"] = val[:120]
        else:
            out["lines"].append(f"{f['label']}: {val}")
    return out


@public_router.post("/api/v1/forms/{fid}/submit")
async def submit(fid: str, request: Request):
    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        return JSONResponse({"error": "bad_json"}, status_code=400, headers=CORS)
    if not ip_limiter.check(_ip(request)) or not form_limiter.check(fid):
        return JSONResponse({"error": "rate_limited"}, status_code=429, headers={**CORS, "Retry-After": "60"})
    row = await _public_form(fid)
    if row is None:
        return JSONResponse({"error": "not_found"}, status_code=404, headers=CORS)
    if str(data.get(HONEYPOT) or "").strip():  # a bot: same answer as success, store nothing
        return JSONResponse({"ok": True, "message": row["success_message"]}, headers=CORS)
    try:
        parts = _clean(_fields(row), data)
    except HTTPException as e:
        return JSONResponse({"error": "invalid", "message": e.detail}, status_code=e.status_code, headers=CORS)
    tenant = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", row["tenant_id"]))
    message = f"Form: {row['name']}\n" + "\n".join(parts["lines"])
    digest = hashlib.sha256(json.dumps([parts["email"], parts["phone"], message], sort_keys=True).encode()).hexdigest()
    await enquiries.capture(
        tenant, "form", f"form:{row['id']}:{digest}", message, email=parts["email"], phone=parts["phone"],
        name=parts["name"], consent_contact=parts["consent"], page_url=(request.headers.get("referer") or "")[:300] or None,
        utm={"form": str(row["id"]), "form_name": row["name"]})
    return JSONResponse({"ok": True, "message": row["success_message"]}, headers=CORS)


EMBED_JS = r"""(function(){var s=document.currentScript,id=s.getAttribute('data-form'),base=s.src.replace(/\/embed\.js.*$/,'');
var box=document.createElement('div');s.parentNode.insertBefore(box,s);
function el(t,p,x){var e=document.createElement(t);for(var k in p||{})e[k]=p[k];(x||[]).forEach(function(c){e.appendChild(c)});return e}
fetch(base).then(function(r){return r.json()}).then(function(f){
var form=el('form'),inputs={},msg=el('p');
f.fields.forEach(function(d){var i,lab=el('label',{textContent:d.label+(d.required?' *':'')});
if(d.type==='textarea')i=el('textarea');else if(d.type==='select'){i=el('select',{},[el('option',{value:'',textContent:'Choose…'})].concat(d.options.map(function(o){return el('option',{value:o,textContent:o})})))}
else if(d.type==='checkbox'||d.type==='consent'){i=el('input',{type:'checkbox'})}
else i=el('input',{type:d.type==='email'?'email':d.type==='phone'?'tel':'text'});
i.name=d.key;i.required=!!d.required;inputs[d.key]=i;form.appendChild(el('div',{},[lab,i]))});
var hp=el('input',{type:'text',name:f.honeypot,tabIndex:-1,autocomplete:'off'});hp.setAttribute('aria-hidden','true');
var w=el('div',{},[hp]);w.style.cssText='position:absolute;left:-9999px;height:0;overflow:hidden';form.appendChild(w);
form.appendChild(el('button',{type:'submit',textContent:'Send'}));form.appendChild(msg);
form.onsubmit=function(e){e.preventDefault();var b={};Object.keys(inputs).forEach(function(k){var i=inputs[k];b[k]=i.type==='checkbox'?i.checked:i.value});b[f.honeypot]=hp.value;
fetch(base+'/submit',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(b)}).then(function(r){return r.json()}).then(function(j){
msg.textContent=j.ok?j.message:(j.message||'Please try again.');if(j.ok)form.reset()}).catch(function(){msg.textContent='Please try again.'})};
box.appendChild(form)})})();"""


@public_router.get("/api/v1/forms/{fid}/embed.js")
async def embed_js(fid: str):
    return Response(EMBED_JS, media_type="application/javascript", headers={**CORS, "Cache-Control": "public, max-age=300"})
