"""A small, explicit undo log for changes the AI makes.

Only supported, reversible kinds are recorded. The target is re-checked at undo time; an entry whose
task changed since the AI created it is refused rather than deleting newer work. This is deliberately
not a general database time machine.
"""
from __future__ import annotations

import json
from datetime import datetime

from . import db

KINDS = ("delete_task", "restore_job", "restore_lead")


def _decode(row) -> dict:
    d = dict(row)
    if isinstance(d.get("payload"), str):
        try:
            d["payload"] = json.loads(d["payload"])
        except json.JSONDecodeError:
            d["payload"] = {}
    return d


async def push(tenant_id, *, actor: str, label: str, kind: str, payload: dict) -> dict | None:
    """Record one reversible change. Never raises into the action that succeeded."""
    if kind not in KINDS:
        return None
    try:
        row = await db.pool().fetchrow(
            "INSERT INTO undo_log (tenant_id,actor,label,kind,payload) VALUES ($1,$2,$3,$4,$5) RETURNING *",
            tenant_id, str(actor or "agent")[:200], str(label or "")[:300], kind, json.dumps(payload))
        return _decode(row)
    except Exception:
        return None


async def listing(tenant_id, limit: int = 30) -> list[dict]:
    rows = await db.pool().fetch(
        "SELECT * FROM undo_log WHERE tenant_id=$1 ORDER BY created_at DESC LIMIT $2",
        tenant_id, max(1, min(100, limit)))
    return [_decode(r) for r in rows]


def _same(current, expected) -> bool:
    if current is None or expected is None:
        return current is None and expected is None
    if isinstance(current, datetime):
        return current.isoformat() == str(expected)
    return str(current) == str(expected)


def _value(key: str, value):
    if value is None:
        return None
    if key.endswith("_at"):
        try:
            return datetime.fromisoformat(str(value))
        except ValueError:
            return None
    return value


async def _restore(tenant_id, undo_id, item: dict, actor: str) -> dict:
    kind = item["kind"]
    table, id_key, fields = {
        "restore_job": ("jobs", "job_id", ("title", "address", "assignee", "status", "notes", "scheduled_at", "done_at")),
        "restore_lead": ("leads", "id", ("status", "value_cents", "notes", "lost_reason", "next_action_at")),
    }[kind]
    ident = item["payload"].get(id_key)
    before = item["payload"].get("before") or {}
    after = item["payload"].get("after") or {}
    if not ident or not before or not after:
        raise ValueError("That undo entry is incomplete")
    current = await db.pool().fetchrow(
        f"SELECT * FROM {table} WHERE id=$1 AND tenant_id=$2", ident, tenant_id)
    if not current:
        raise ValueError("That record is gone")
    for key, expected in after.items():
        if key in fields and not _same(current[key], expected):
            raise ValueError("That record changed after the change, so it was not undone")
    sets, args = [], [ident, tenant_id]
    for key, value in before.items():
        if key not in fields:
            continue
        args.append(_value(key, value))
        sets.append(f"{key}=${len(args)}")
    if not sets:
        raise ValueError("Nothing to restore")
    await db.pool().execute(
        f"UPDATE {table} SET {', '.join(sets)}, updated_at=now() WHERE id=$1 AND tenant_id=$2", *args)
    await db.pool().execute(
        "UPDATE undo_log SET undone_at=now(), undone_by=$2 WHERE id=$1 AND tenant_id=$3",
        undo_id, str(actor or "")[:200], tenant_id)
    return {"undone": True, "kind": kind}


async def apply(tenant_id, undo_id, actor: str = "") -> dict:
    row = await db.pool().fetchrow("SELECT * FROM undo_log WHERE id=$1 AND tenant_id=$2", undo_id, tenant_id)
    if not row:
        raise LookupError("Undo entry not found")
    item = _decode(row)
    if item["undone_at"]:
        raise ValueError("That change was already undone")
    kind, payload = item["kind"], item["payload"]
    if kind in ("restore_job", "restore_lead"):
        return await _restore(tenant_id, undo_id, item, actor)
    if kind == "delete_task":
        try:
            task_id = int(payload.get("task_id"))
        except (TypeError, ValueError):
            raise ValueError("That undo entry has no usable to-do id") from None
        title = payload.get("title") or ""
        task = await db.pool().fetchrow("SELECT id,title FROM tasks WHERE id=$1 AND tenant_id=$2", task_id, tenant_id)
        if not task:
            raise ValueError("That to-do is already gone")
        if task["title"] != title:
            raise ValueError("That to-do changed after the AI made it, so it was not deleted")
        await db.pool().execute("DELETE FROM tasks WHERE id=$1 AND tenant_id=$2", task_id, tenant_id)
        await db.pool().execute(
            "UPDATE undo_log SET undone_at=now(), undone_by=$2 WHERE id=$1 AND tenant_id=$3",
            undo_id, str(actor or "")[:200], tenant_id)
        return {"undone": True, "kind": kind, "task_id": str(task_id)}
    raise ValueError("Unsupported undo kind")
