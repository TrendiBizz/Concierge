"""Undo log: an AI-created to-do can be reversed once, and only while it is unchanged."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app import agent_runtime
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


class Reply:
    def __init__(self, content="", calls=None):
        self.content = content
        self.tool_calls = calls or []


class Call:
    def __init__(self, name, arguments):
        self.id = "call-1"
        self.function = SimpleNamespace(name=name, arguments=json.dumps(arguments))


@pytest.fixture(autouse=True)
def _restore_llm(monkeypatch):
    monkeypatch.setattr(agent_runtime.llm, "complete", agent_runtime.llm.complete)


def _agent_makes_task():
    calls = []

    async def fake(messages, **kwargs):
        calls.append(messages)
        if len(calls) == 1:
            return Reply("", [Call("create_task", {"title": "Quote follow-up"})])
        return Reply("Done.")

    return fake


async def _wait(pool, rid):
    for _ in range(100):
        row = await pool.fetchrow("SELECT status FROM agent_runs WHERE id=$1", rid)
        if row["status"] in ("done", "failed", "cancelled"):
            return
        await asyncio.sleep(0.05)
    raise AssertionError("run did not finish")


def test_agent_created_to_do_can_be_undone_once():
    async def run():
        pool = await _pool()
        try:
            tenant = await _tenant("acme", "pk1")
            agent_runtime.llm.complete = _agent_makes_task()
            async with _client(tenant) as c:
                rid = (await c.post("/owner/agent-runs", json={"task": "Follow up", "profile": "general"})).json()["run"]["id"]
                await _wait(pool, rid)
                assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1", tenant) == 1
                entries = (await c.get("/owner/undo")).json()["entries"]
                assert len(entries) == 1 and entries[0]["kind"] == "delete_task"
                assert (await c.post(f"/owner/undo/{entries[0]['id']}")).status_code == 200
                assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1", tenant) == 0
                assert (await c.post(f"/owner/undo/{entries[0]['id']}")).status_code == 409
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_undo_refuses_when_the_to_do_changed_and_is_tenant_scoped():
    async def run():
        pool = await _pool()
        try:
            mine, theirs = await _tenant("acme", "pk1"), await _tenant("other", "pk2")
            agent_runtime.llm.complete = _agent_makes_task()
            async with _client(mine) as c:
                rid = (await c.post("/owner/agent-runs", json={"task": "Follow up"})).json()["run"]["id"]
                await _wait(pool, rid)
                entry = (await c.get("/owner/undo")).json()["entries"][0]
                await pool.execute("UPDATE tasks SET title='Owner changed this' WHERE tenant_id=$1", mine)
                refused = await c.post(f"/owner/undo/{entry['id']}")
                assert refused.status_code == 409 and "changed" in refused.json()["detail"]
                assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1", mine) == 1
            async with _client(theirs, "owner@other.test") as c:
                assert (await c.post(f"/owner/undo/{entry['id']}")).status_code == 404
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_job_status_and_lead_status_are_reversible():
    async def run():
        pool = await _pool()
        try:
            tenant = await _tenant("acme", "pk1")
            async with _client(tenant) as c:
                job = (await c.post("/owner/jobs", json={"title": "Fix tap", "address": "1 High St"})).json()
                moved = await c.patch(f"/owner/jobs/{job['id']}", json={"status": "in_progress"})
                assert moved.status_code == 200
                entries = (await c.get("/owner/undo")).json()["entries"]
                job_entry = next(e for e in entries if e["kind"] == "restore_job")
                assert (await c.post(f"/owner/undo/{job_entry['id']}")).status_code == 200
                assert (await c.get(f"/owner/jobs/{job['id']}")).json()["status"] == "scheduled"

                lead = await pool.fetchval(
                    "INSERT INTO leads (tenant_id,channel,status) VALUES ($1,'chat','new') RETURNING id", tenant)
                assert (await c.patch(f"/owner/crm/leads/{lead}", json={"status": "won"})).status_code == 200
                entries = (await c.get("/owner/undo")).json()["entries"]
                lead_entry = next(e for e in entries if e["kind"] == "restore_lead")
                assert (await c.post(f"/owner/undo/{lead_entry['id']}")).status_code == 200
                assert await pool.fetchval("SELECT status FROM leads WHERE id=$1", lead) == "new"
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
