"""Agent runs: profiles, durable checkpoints, tool allowlist, quote verification, tenant isolation."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app import agent_runtime
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


@pytest.fixture(autouse=True)
def _restore_llm(monkeypatch):
    """Each test replaces llm.complete; restore the real one for every other test file."""
    monkeypatch.setattr(agent_runtime.llm, "complete", agent_runtime.llm.complete)


class Reply:
    def __init__(self, content="", calls=None):
        self.content = content
        self.tool_calls = calls or []


class Call:
    def __init__(self, name, arguments, cid="call-1"):
        self.id = cid
        self.function = SimpleNamespace(name=name, arguments=json.dumps(arguments))


async def _wait(pool, run_id, timeout=5.0):
    for _ in range(100):
        row = await pool.fetchrow("SELECT status, result, error FROM agent_runs WHERE id=$1", run_id)
        if row["status"] in ("done", "failed", "cancelled"):
            return row
        await asyncio.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish")


def test_profile_parser_rejects_unknown_tools_and_bad_name():
    good = "---\nname: helper\ntools: business_context, create_task\nminutes: 5\nrounds: 4\n---\nDo it."
    p = agent_runtime.parse_profile(good)
    assert p["tools"] == ["business_context", "create_task"] and p["minutes"] == 5
    with pytest.raises(ValueError):
        agent_runtime.parse_profile(good.replace("create_task", "run_shell"))
    with pytest.raises(ValueError):
        agent_runtime.parse_profile(good.replace("helper", "Bad Name"))


def test_run_is_tenant_scoped_and_writes_the_final_result():
    async def run():
        pool = await _pool()
        try:
            mine, theirs = await _tenant("acme", "pk1"), await _tenant("other", "pk2")
            seen = {}

            async def fake(messages, **kwargs):
                seen["messages"] = messages
                return Reply("Final answer from the agent.")

            agent_runtime.llm.complete = fake
            async with _client(mine) as c:
                profiles = (await c.get("/owner/agent-runs/profiles")).json()["profiles"]
                assert {p["name"] for p in profiles} >= {"general", "researcher", "quote_chaser"}
                created = await c.post("/owner/agent-runs", json={"task": "Summarise the week", "profile": "general", "rounds": 3})
                assert created.status_code == 200, created.text
                rid = created.json()["run"]["id"]
                row = await _wait(pool, rid)
                assert row["status"] == "done" and row["result"] == "Final answer from the agent."
                detail = (await c.get(f"/owner/agent-runs/{rid}")).json()
                assert detail["profile"] == "general" and detail["rounds"] == 1 and "checkpoint" not in detail
            async with _client(theirs, "owner@other.test") as c:
                assert (await c.get(f"/owner/agent-runs/{rid}")).status_code == 404
                assert (await c.post(f"/owner/agent-runs/{rid}/cancel")).status_code == 404
            async with _client(mine, role="viewer") as c:
                assert (await c.get("/owner/agent-runs")).status_code == 200
                assert (await c.post("/owner/agent-runs", json={"task": "x"})).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_tool_call_creates_one_to_do_and_is_recorded_as_a_step():
    async def run():
        pool = await _pool()
        try:
            tenant = await _tenant("acme", "pk1")
            calls = []

            async def fake(messages, **kwargs):
                calls.append(messages)
                if len(calls) == 1:
                    return Reply("", [Call("create_task", {"title": "Call the customer", "notes": "quote 42"})])
                return Reply("Created the follow-up.")

            agent_runtime.llm.complete = fake
            async with _client(tenant) as c:
                rid = (await c.post("/owner/agent-runs", json={"task": "Make the follow-up", "profile": "general"})).json()["run"]["id"]
                row = await _wait(pool, rid)
                assert row["status"] == "done" and row["result"] == "Created the follow-up."
                assert await pool.fetchval("SELECT count(*) FROM tasks WHERE tenant_id=$1", tenant) == 1
                step = await pool.fetchrow("SELECT kind, summary, payload FROM agent_steps WHERE run_id=$1", rid)
                assert step["kind"] == "tool" and json.loads(step["payload"])["name"] == "create_task"
                assert any(m.get("role") == "tool" and "CREATED to-do" in m.get("content", "") for m in calls[-1])
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_quote_verification_rejects_a_fabricated_quote_and_accepts_a_real_one():
    async def run():
        pool = await _pool()
        try:
            tenant = await _tenant("acme", "pk1")
            checkpoint = {"pages": {"https://example.test/page": "The council requires a permit for this work."}}
            tenant_row = dict(await pool.fetchrow("SELECT * FROM tenants WHERE id=$1", tenant))
            bad = await agent_runtime._run_tool(
                "record_finding", {"claim": "A permit is required", "source_url": "https://example.test/page",
                                   "quote": "No permit is needed"}, tenant_row, checkpoint)
            assert bad.startswith("REJECTED") and not checkpoint.get("findings")
            good = await agent_runtime._run_tool(
                "record_finding", {"claim": "A permit is required", "source_url": "https://example.test/page",
                                   "quote": "council requires a permit"}, tenant_row, checkpoint)
            assert good.startswith("RECORDED") and checkpoint["findings"][0]["verified"] is True
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_cancel_stops_a_queued_run():
    async def run():
        pool = await _pool()
        try:
            tenant = await _tenant("acme", "pk1")

            async def slow(messages, **kwargs):
                await asyncio.sleep(30)
                return Reply("late")

            agent_runtime.llm.complete = slow
            async with _client(tenant) as c:
                rid = (await c.post("/owner/agent-runs", json={"task": "long job"})).json()["run"]["id"]
                assert (await c.post(f"/owner/agent-runs/{rid}/cancel")).status_code == 200
                row = await _wait(pool, rid)
                assert row["status"] == "cancelled"
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_researcher_rejects_a_fabricated_quote_and_lists_only_verified_sources(monkeypatch):
    async def run():
        pool = await _pool()
        try:
            tenant = await _tenant("acme", "pk1")

            async def fake_fetch(url):
                return url, "The council requires a permit for this work."

            monkeypatch.setattr(agent_runtime, "_fetch", fake_fetch)
            steps = []

            async def fake(messages, **kwargs):
                steps.append(messages)
                if len(steps) == 1:
                    return Reply("", [Call("record_finding", {
                        "claim": "No permit is needed", "source_url": "https://example.test/a",
                        "quote": "No permit is needed"})])
                return Reply("The work does not need a permit.")

            agent_runtime.llm.complete = fake
            async with _client(tenant) as c:
                rid = (await c.post("/owner/agent-runs", json={"task": "Does this need a permit?",
                                                               "profile": "researcher"})).json()["run"]["id"]
                row = await _wait(pool, rid)
                assert row["status"] == "done"
                assert "No verified source was recorded" in row["result"]
                detail = (await c.get(f"/owner/agent-runs/{rid}")).json()
                assert detail["findings"] == []
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_researcher_appends_a_checked_source_list(monkeypatch):
    async def run():
        pool = await _pool()
        try:
            tenant = await _tenant("acme", "pk1")

            async def fake_fetch(url):
                return url, "The council requires a permit for this work."

            monkeypatch.setattr(agent_runtime, "_fetch", fake_fetch)
            calls = []

            async def fake(messages, **kwargs):
                calls.append(messages)
                if len(calls) == 1:
                    return Reply("", [Call("record_finding", {
                        "claim": "A permit is required", "source_url": "https://example.test/a",
                        "quote": "council requires a permit"})])
                return Reply("A permit is required (https://example.test/a).")

            agent_runtime.llm.complete = fake
            async with _client(tenant) as c:
                rid = (await c.post("/owner/agent-runs", json={"task": "Does this need a permit?",
                                                               "profile": "researcher"})).json()["run"]["id"]
                row = await _wait(pool, rid)
                assert "Verified sources (quote checked by Concierge)" in row["result"]
                assert "https://example.test/a" in row["result"]
                detail = (await c.get(f"/owner/agent-runs/{rid}")).json()
                assert detail["findings"][0]["verified"] is True
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_a_run_resumes_from_its_saved_checkpoint():
    async def run():
        pool = await _pool()
        try:
            tenant = await _tenant("acme", "pk1")
            rid = await pool.fetchval(
                "INSERT INTO agent_runs (tenant_id,profile,title,task,status,checkpoint) "
                "VALUES ($1,'general','Resume','Finish this','running',$2) RETURNING id",
                tenant, json.dumps({"messages": [
                    {"role": "user", "content": "earlier request"},
                    {"role": "assistant", "content": "prior answer"}]}))
            seen = {}

            async def fake(messages, **kwargs):
                seen["messages"] = messages
                return Reply("resumed and finished")

            agent_runtime.llm.complete = fake
            await agent_runtime.execute_run(rid, tenant)
            assert any(m.get("content") == "prior answer" for m in seen["messages"])
            row = await pool.fetchrow("SELECT status,result FROM agent_runs WHERE id=$1", rid)
            assert row["status"] == "done" and row["result"] == "resumed and finished"
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_a_live_lease_blocks_a_second_worker_and_an_expired_one_is_reclaimed():
    async def run():
        pool = await _pool()
        try:
            tenant = await _tenant("acme", "pk1")
            rid = await pool.fetchval(
                "INSERT INTO agent_runs (tenant_id,profile,title,task,status) VALUES ($1,'general','Lease','x','queued') RETURNING id",
                tenant)
            await pool.execute(
                "UPDATE agent_runs SET lease_owner='other-worker', lease_until=now() + interval '5 minutes' WHERE id=$1", rid)
            assert await agent_runtime._claim(rid) is None
            await pool.execute(
                "UPDATE agent_runs SET lease_until=now() - interval '1 second' WHERE id=$1", rid)
            claimed = await agent_runtime._claim(rid)
            assert claimed and claimed["lease_owner"] == agent_runtime.WORKER_ID
            assert (await agent_runtime._heartbeat(rid))["status"] == "running"
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_message_trim_does_not_orphan_a_tool_result():
    call = {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
                                                                "function": {"name": "list_tasks", "arguments": "{}"}}]}
    messages = [{"role": "user", "content": "start"}, call] + [{"role": "tool", "tool_call_id": "c1", "content": "ok"}]
    messages += [{"role": "assistant", "content": str(i)} for i in range(40)]
    trimmed = agent_runtime._trim(messages)
    assert not any(m.get("role") == "tool" for m in trimmed[:1])
    assert len(trimmed) <= agent_runtime.MAX_MESSAGES


def test_search_results_are_parsed_and_returned_to_the_model(monkeypatch):
    html = ('<a class="result__a" href="https://example.test/a">First <b>result</b></a>'
            '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.test%2Fb">Second</a>'
            '<a class="result__a" href="https://example.test/a">Duplicate</a>')
    assert agent_runtime._parse_search(html) == [
        ("https://example.test/a", "First result"), ("https://example.test/b", "Second")]

    async def fake_search(query):
        assert query == "roof repair"
        return [("https://example.test/a", "First")]

    monkeypatch.setattr(agent_runtime, "_search_web", fake_search)
    out = asyncio.run(agent_runtime._run_tool("search_web", {"query": "roof repair"}, {}, {}))
    assert "1. https://example.test/a — First" in out
