"""Recurring invoices: each due schedule makes exactly one copy, missed periods do not burst."""
import asyncio
from datetime import date, timedelta

import pytest

from app import invoices
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def test_month_steps_clamp_to_month_end():
    assert invoices.advance(date(2026, 1, 31), "monthly") == date(2026, 2, 28)
    assert invoices.advance(date(2026, 11, 30), "quarterly") == date(2027, 2, 28)
    assert invoices.advance(date(2026, 12, 15), "monthly") == date(2027, 1, 15)
    assert invoices.advance(date(2028, 2, 29), "yearly") == date(2029, 2, 28)


def test_schedule_creates_one_copy_per_due_date_and_stops_at_max():
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            await pool.execute("UPDATE tenants SET invoice_sequence=1 WHERE id=$1", a)
            lead = await pool.fetchval("INSERT INTO leads(tenant_id,name,message,source_key) VALUES($1,'Ann','hi','k') RETURNING id", a)
            q = await pool.fetchval(
                "INSERT INTO quotations(tenant_id,lead_id,title,currency,lines,contact,tax_basis_points,subtotal_cents,tax_cents,total_cents) "
                "VALUES($1,$2,'Job','NZD','[]'::jsonb,'{}'::jsonb,1500,10000,1500,11500) RETURNING id", a, lead)
            inv = await pool.fetchval(
                "INSERT INTO invoices(tenant_id,quotation_id,number,total_cents,due_cents,balance_cents,lines,issued_on,due_on,public_token) "
                "VALUES($1,$2,'A-0001',11500,11500,11500,'[]'::jsonb,current_date-30,current_date-23,'tok1') RETURNING id", a, q)
            async with _client(a) as c:
                assert (await c.post(f"/owner/invoices/{inv}/repeat", json={"every": "daily"})).status_code == 400
                past = (await c.post(f"/owner/invoices/{inv}/repeat", json={"every": "weekly", "start_on": str(date.today())}))
                assert past.status_code == 400
                r = await c.post(f"/owner/invoices/{inv}/repeat", json={"every": "weekly", "max_runs": 2})
                assert r.status_code == 200, r.text
            async with _client(b) as c:
                assert (await c.post(f"/owner/invoices/{inv}/repeat", json={"every": "weekly"})).status_code == 404
            assert await invoices.run_due_schedules() == 0                       # not due yet
            await pool.execute("UPDATE invoice_schedules SET next_on=current_date-20")
            assert await invoices.run_due_schedules() == 1                       # 3 missed weeks: ONE copy, not a burst
            assert await invoices.run_due_schedules() == 0                       # same day again: nothing
            rows = await pool.fetch("SELECT number,total_cents,due_on-issued_on AS terms,public_token FROM invoices WHERE schedule_id IS NOT NULL")
            assert len(rows) == 1 and rows[0]["total_cents"] == 11500 and rows[0]["terms"] == 7 and rows[0]["number"] != "A-0001"
            await pool.execute("UPDATE invoice_schedules SET next_on=current_date")
            assert await invoices.run_due_schedules() == 1
            assert not await pool.fetchval("SELECT active FROM invoice_schedules")   # max_runs=2 reached
            await pool.execute("UPDATE invoice_schedules SET next_on=current_date")
            assert await invoices.run_due_schedules() == 0
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())


def test_auto_send_emails_each_copy_once_and_only_when_ticked():
    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            await pool.execute("UPDATE tenants SET invoice_sequence=1 WHERE id=$1", a)
            lead = await pool.fetchval("INSERT INTO leads(tenant_id,name,message,source_key) VALUES($1,'Ann','hi','k') RETURNING id", a)
            q = await pool.fetchval(
                "INSERT INTO quotations(tenant_id,lead_id,title,currency,lines,contact,tax_basis_points,subtotal_cents,tax_cents,total_cents) "
                "VALUES($1,$2,'Job','NZD','[]'::jsonb,'{\"name\":\"Ann Lee\",\"email\":\"ann@example.com\"}'::jsonb,1500,10000,1500,11500) RETURNING id", a, lead)
            inv = await pool.fetchval(
                "INSERT INTO invoices(tenant_id,quotation_id,number,total_cents,due_cents,balance_cents,lines,issued_on,due_on,public_token) "
                "VALUES($1,$2,'A-0001',11500,11500,11500,'[]'::jsonb,current_date-30,current_date-23,'tok1') RETURNING id", a, q)
            async with _client(a) as c:
                off = (await c.post(f"/owner/invoices/{inv}/repeat", json={"every": "weekly"})).json()
                assert off["auto_send"] is False
                await pool.execute("UPDATE invoice_schedules SET next_on=current_date-1")
                assert await invoices.run_due_schedules() == 1                                 # unticked: copy made, nothing emailed
                assert await pool.fetchval("SELECT count(*) FROM outbox WHERE tenant_id=$1 AND kind='customer_invoice'", a) == 0
                await c.delete(f"/owner/invoices/schedules/{off['id']}")
                on = (await c.post(f"/owner/invoices/{inv}/repeat", json={"every": "weekly", "auto_send": True})).json()
                assert on["auto_send"] is True
            await pool.execute("UPDATE invoice_schedules SET next_on=current_date-1 WHERE active")
            assert await invoices.run_due_schedules() == 1
            mail = await pool.fetch("SELECT to_addr,subject,body FROM outbox WHERE tenant_id=$1 AND kind='customer_invoice'", a)
            assert len(mail) == 1 and mail[0]["to_addr"] == "ann@example.com" and "/invoice/" in mail[0]["body"] and "Hi Ann" in mail[0]["body"]
            assert await invoices.run_due_schedules() == 0
            assert await pool.fetchval("SELECT count(*) FROM outbox WHERE tenant_id=$1 AND kind='customer_invoice'", a) == 1
            await pool.execute("UPDATE quotations SET contact='{}'::jsonb")                  # no customer email: invoice still made, no mail
            await pool.execute("UPDATE invoice_schedules SET next_on=current_date-1")
            assert await invoices.run_due_schedules() == 1
            assert await pool.fetchval("SELECT count(*) FROM outbox WHERE tenant_id=$1 AND kind='customer_invoice'", a) == 1
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
