"""A small, explicit undo log for changes the AI makes.

Only supported, reversible kinds are recorded. The target is re-checked at undo time; an entry whose
task changed since the AI created it is refused rather than deleting newer work. This is deliberately
not a general database time machine.
"""
from __future__ import annotations

import json

from . import db

KINDS = ("delete_task",)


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


async def apply(tenant_id, undo_id, actor: str = "") -> dict:
    row = await db.pool().fetchrow("SELECT * FROM undo_log WHERE id=$1 AND tenant_id=$2", undo_id, tenant_id)
    if not row:
        raise LookupError("Undo entry not found")
    item = _decode(row)
    if item["undone_at"]:
        raise ValueError("That change was already undone")
    kind, payload = item["kind"], item["payload"]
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
