"""Owner API for durable agent runs: profiles, start, list, detail, cancel and steer."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import agent_runtime, owner_auth

router = APIRouter(prefix="/owner/agent-runs", tags=["agent-runs"])


class RunIn(BaseModel):
    task: str = Field(min_length=1, max_length=8000)
    profile: str = Field(default="general", max_length=32)
    minutes: int | None = Field(default=None, ge=1, le=30)
    rounds: int | None = Field(default=None, ge=1, le=60)


class SteerIn(BaseModel):
    note: str = Field(min_length=1, max_length=2000)


@router.get("/profiles")
async def list_profiles(_: dict = Depends(owner_auth.current_user)):
    return {"profiles": [{k: p[k] for k in ("name", "title", "description", "tools", "minutes", "rounds")}
                         for p in agent_runtime.profiles().values()]}


@router.get("")
async def list_runs(limit: int = 100, user: dict = Depends(owner_auth.current_user)):
    return {"runs": await agent_runtime.list_runs(user["tenant_id"], limit)}


@router.post("")
async def start_run(body: RunIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    try:
        run = await agent_runtime.create_run(user["tenant_id"], body.profile, body.task,
                                             minutes=body.minutes, rounds=body.rounds,
                                             created_by=user.get("id"))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    agent_runtime.start(run["id"], user["tenant_id"])
    return {"run": {k: run[k] for k in ("id", "profile", "title", "status", "budget_minutes",
                                         "budget_rounds", "created_at")}}


@router.get("/{run_id}")
async def get_run(run_id: UUID, user: dict = Depends(owner_auth.current_user)):
    run = await agent_runtime.get_run(user["tenant_id"], run_id)
    if not run:
        raise HTTPException(404, "Agent run not found")
    return run


@router.post("/{run_id}/cancel")
async def cancel_run(run_id: UUID, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if not await agent_runtime.cancel(user["tenant_id"], run_id):
        raise HTTPException(404, "Agent run not found or already finished")
    return {"cancelled": True}


@router.post("/{run_id}/steer")
async def steer_run(run_id: UUID, body: SteerIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "editor")
    if not await agent_runtime.steer(user["tenant_id"], run_id, body.note):
        raise HTTPException(404, "Agent run not found or already finished")
    return {"steered": True}
