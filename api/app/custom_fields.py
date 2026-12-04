"""Custom fields on contacts: the owner defines typed fields (text, number, date, select, checkbox);
values are stored per contact in customer_cases.custom and can filter the contact list."""
import json
import re
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, owner_auth

router = APIRouter(tags=["custom-fields"])
MAX_FIELDS = 30


class FieldIn(BaseModel):
    label: str = Field(min_length=1, max_length=60)
    type: Literal["text", "number", "date", "select", "checkbox"]
    options: list[str] = Field(default_factory=list, max_length=30)


class ValuesIn(BaseModel):
    values: dict[str, str | int | float | bool | None] = Field(max_length=MAX_FIELDS)


def _opts(r) -> list[str]:
    return json.loads(r["options"]) if isinstance(r["options"], str) else r["options"]


def normalise(d, raw):
    """Typed, validated value for field def `d`; None clears it. Raises 422 on a bad value."""
    if raw is None or raw == "":
        return None
    t = d["type"]
    try:
        if t == "text":
            return str(raw).strip()[:200]
        if t == "number":
            if isinstance(raw, bool):
                raise ValueError
            n = float(raw)
            if n != n or abs(n) > 1e12:
                raise ValueError
            return int(n) if n == int(n) else n
        if t == "date":
            return date.fromisoformat(str(raw)).isoformat()
        if t == "select":
            if str(raw) not in _opts(d):
                raise ValueError
            return str(raw)
        if t == "checkbox":
            if isinstance(raw, bool):
                return raw
            if str(raw).lower() in ("true", "yes", "1", "on"):
                return True
            if str(raw).lower() in ("false", "no", "0", "off"):
                return False
            raise ValueError
    except (ValueError, TypeError):
        raise HTTPException(422, f"'{d['label']}' needs a valid {t} value") from None


async def _defs(tenant_id):
    return await db.pool().fetch("SELECT key,label,type,options FROM custom_field_defs WHERE tenant_id=$1 ORDER BY created_at", tenant_id)


def _def_view(r) -> dict:
    return {"key": r["key"], "label": r["label"], "type": r["type"], "options": _opts(r)}


async def filter_value(tenant_id, key: str, raw: str) -> str:
    """Text form of `raw` as it is stored in jsonb (->>), for the contact list filter."""
    d = await db.pool().fetchrow("SELECT key,label,type,options FROM custom_field_defs WHERE tenant_id=$1 AND key=$2", tenant_id, key)
    if d is None:
        raise HTTPException(404, "No such custom field")
    v = normalise(d, raw)
    return "" if v is None else (str(v).lower() if isinstance(v, bool) else str(v))


@router.get("/owner/custom-fields")
async def list_fields(user: dict = Depends(owner_auth.current_user)):
    return {"fields": [_def_view(r) for r in await _defs(user["tenant_id"])]}


@router.post("/owner/custom-fields")
async def add_field(body: FieldIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    key = re.sub(r"[^a-z0-9]+", "_", body.label.lower()).strip("_")[:30] or "field"
    if key[0].isdigit():
        key = "f_" + key
    options = [o.strip()[:60] for o in body.options if o.strip()]
    if body.type == "select" and not options:
        raise HTTPException(400, "A choice field needs options")
    if await db.pool().fetchval("SELECT count(*) FROM custom_field_defs WHERE tenant_id=$1", user["tenant_id"]) >= MAX_FIELDS:
        raise HTTPException(400, f"Up to {MAX_FIELDS} custom fields")
    row = await db.pool().fetchrow(
        "INSERT INTO custom_field_defs(tenant_id,key,label,type,options) VALUES($1,$2,$3,$4,$5::jsonb) "
        "ON CONFLICT (tenant_id,key) DO NOTHING RETURNING key,label,type,options",
        user["tenant_id"], key, body.label.strip(), body.type, json.dumps(options if body.type == "select" else []))
    if row is None:
        raise HTTPException(409, "A field with that name already exists")
    return _def_view(row)


@router.delete("/owner/custom-fields/{key}")
async def delete_field(key: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    ok = await db.pool().fetchval("DELETE FROM custom_field_defs WHERE tenant_id=$1 AND key=$2 RETURNING true", user["tenant_id"], key)
    if not ok:
        raise HTTPException(404, "Field not found")
    await db.pool().execute("UPDATE customer_cases SET custom = custom - $2 WHERE tenant_id=$1 AND custom ? $2", user["tenant_id"], key)
    return {"ok": True}


@router.get("/owner/contacts/{case_key}/custom")
async def get_values(case_key: str, user: dict = Depends(owner_auth.current_user)):
    row = await db.pool().fetchrow("SELECT custom FROM customer_cases WHERE tenant_id=$1 AND case_key=$2", user["tenant_id"], case_key.strip().lower()[:200])
    if row is None:
        raise HTTPException(404, "Unknown contact")
    vals = json.loads(row["custom"]) if isinstance(row["custom"], str) else row["custom"]
    return {"fields": [_def_view(r) for r in await _defs(user["tenant_id"])], "values": vals}


@router.put("/owner/contacts/{case_key}/custom")
async def set_values(case_key: str, body: ValuesIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    defs = {r["key"]: r for r in await _defs(user["tenant_id"])}
    patch, clear = {}, []
    for k, raw in body.values.items():
        if k not in defs:
            raise HTTPException(422, f"Unknown field '{k}'")
        v = normalise(defs[k], raw)
        (clear.append(k) if v is None else patch.__setitem__(k, v))
    row = await db.pool().fetchrow(
        "UPDATE customer_cases SET custom = (custom - $4::text[]) || $3::jsonb, updated_at=now() "
        "WHERE tenant_id=$1 AND case_key=$2 RETURNING custom",
        user["tenant_id"], case_key.strip().lower()[:200], json.dumps(patch), clear)
    if row is None:
        raise HTTPException(404, "Unknown contact")
    return {"values": json.loads(row["custom"]) if isinstance(row["custom"], str) else row["custom"]}
