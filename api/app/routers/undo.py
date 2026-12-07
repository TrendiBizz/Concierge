"""Owner API for the AI change log: list recent reversible changes and undo one."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from .. import owner_auth, undo

router = APIRouter(prefix="/owner/undo", tags=["undo"])


@router.get("")
async def list_undo(limit: int = 30, user: dict = Depends(owner_auth.current_user)):
    return {"entries": await undo.listing(user["tenant_id"], limit)}


@router.post("/{undo_id}")
async def apply_undo(undo_id: UUID, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    try:
        return await undo.apply(user["tenant_id"], undo_id, user.get("email") or user.get("id") or "")
    except LookupError:
        raise HTTPException(404, "Undo entry not found") from None
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
