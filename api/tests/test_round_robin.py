"""Round-robin: rotates across active in-rotation editors/owners, skips viewers/inactive/opted-out, off by default, never overrides."""
import asyncio
import uuid

import pytest

from app import round_robin
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_round_robin():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            users = {}
            for name, role in (("o", "owner"), ("e1", "editor"), ("v", "viewer"), ("e2", "editor"), ("gone", "editor")):
                users[name] = await pool.fetchval(
                    "INSERT INTO tenant_users(tenant_id,email,role,password_hash) VALUES($1,$2,$3,'x') RETURNING id", a, f"{name}@acme.test", role)
            await pool.execute("UPDATE tenant_users SET active=false WHERE id=$1", users["gone"])
            tenant = {"id": a}
            mk = lambda t=a: pool.fetchval("INSERT INTO leads(tenant_id,name,message) VALUES($1,'x','y') RETURNING id", t)
            first = await mk()
            assert await round_robin.assign(tenant, {"id": first}) is None            # off by default
            async with _client(a) as c:
                assert (await c.put("/owner/round-robin", json={"enabled": True})).status_code == 200
                assert (await c.put(f"/owner/round-robin/members/{users['e2']}", json={"in_rotation": False})).status_code == 200
                assert (await c.put(f"/owner/round-robin/members/{uuid.uuid4()}", json={"in_rotation": True})).status_code == 404
                assert (await c.put(f"/owner/round-robin/members/{users['e2']}", json={"in_rotation": True})).status_code == 200
            got = [await round_robin.assign(tenant, {"id": await mk()}) for _ in range(5)]
            assert got == [users["o"], users["e1"], users["e2"], users["o"], users["e1"]]   # viewer + inactive skipped
            assert await pool.fetchval("SELECT count(*) FROM leads WHERE tenant_id=$1 AND assigned_to=$2", a, users["v"]) == 0
            assigned = await mk()
            await pool.execute("UPDATE leads SET assigned_to=$2 WHERE id=$1", assigned, users["e1"])
            assert await round_robin.assign(tenant, {"id": assigned, "assigned_to": users["e1"]}) is None   # never overrides
            await pool.execute("UPDATE tenant_users SET in_rotation=false WHERE id=$1", users["o"])
            assert await round_robin.assign(tenant, {"id": await mk()}) in (users["e1"], users["e2"])        # opted-out skipped
            await pool.execute("UPDATE tenant_users SET in_rotation=false WHERE tenant_id=$1", a)
            assert await round_robin.assign(tenant, {"id": await mk()}) is None                              # nobody eligible: lead stays unassigned
            async with _client(b) as c:                                                                       # isolation
                assert (await c.get("/owner/round-robin")).json() == {"enabled": False, "members": []}
            async with _client(a, role="editor") as c:
                assert (await c.put("/owner/round-robin", json={"enabled": False})).status_code == 403
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
