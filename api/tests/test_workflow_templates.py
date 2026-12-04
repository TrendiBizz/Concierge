"""Trade follow-up templates: added once, wording per trade, valid workflows, isolation, viewer blocked."""
import asyncio

import pytest

from app import workflow_templates, workflows
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_every_template_is_a_valid_workflow():
    for trade in workflow_templates.TRADES:
        for wf in workflow_templates.build(trade):
            workflows.WorkflowIn(**wf)


def test_apply_template():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            async with _client(a) as c:
                assert (await c.post("/owner/workflow-templates/astronaut")).status_code == 404
                r = (await c.post("/owner/workflow-templates/plumber")).json()
                assert len(r["added"]) == 2
                assert (await c.post("/owner/workflow-templates/plumber")).json()["added"] == []     # no duplicates
                names = [w["name"] for w in (await c.get("/owner/workflows")).json()["workflows"]]
                assert "Thank new enquiries" in names and len(names) == 2
            async with _client(b) as c:
                assert (await c.get("/owner/workflows")).json()["workflows"] == []
            async with _client(a, role="viewer") as c:
                assert (await c.post("/owner/workflow-templates/plumber")).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
