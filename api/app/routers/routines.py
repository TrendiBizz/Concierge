"""Owner API for time-based routines: list, create, edit, enable/disable, delete."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import owner_auth, routines

router = APIRouter(prefix="/owner/routines", tags=["routines"])


class RoutineIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    trigger: dict
    action: dict
    quiet: dict = Field(default_factory=dict)
    enabled: bool = True


class RoutinePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    trigger: dict | None = None
    action: dict | None = None
    quiet: dict | None = None
    enabled: bool | None = None


@router.get("")
async def list_routines(user: dict = Depends(owner_auth.current_user)):
    return {"routines": await routines.list_routines(user["tenant_id"])}


@router.post("")
async def create_routine(body: RoutineIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    try:
        return await routines.create(user["tenant_id"], body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.patch("/{routine_id}")
async def update_routine(routine_id: UUID, body: RoutinePatch, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    try:
        row = await routines.update(user["tenant_id"], routine_id, body.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    if not row:
        raise HTTPException(404, "Routine not found")
    return row


@router.delete("/{routine_id}")
async def delete_routine(routine_id: UUID, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if not await routines.delete(user["tenant_id"], routine_id):
        raise HTTPException(404, "Routine not found")
    return {"deleted": True}
