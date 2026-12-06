"""Surveys, quizzes and conditional logic on the form builder."""
import asyncio

import httpx
import pytest

from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

pytestmark = pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")


def _pub():
    from app import main as app_main
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_main.app), base_url="http://test")


def _no_limits(monkeypatch):
    from app import form_builder
    monkeypatch.setattr(form_builder.ip_limiter, "check", lambda k: True)
    monkeypatch.setattr(form_builder.form_limiter, "check", lambda k: True)


def F(key, label, typ, **kw):
    return {"key": key, "label": label, "type": typ, **kw}


def test_conditional_fields_server_side_and_embed_logic(monkeypatch):
    _no_limits(monkeypatch)
    async def run():
        await _pool()
        try:
            a = await _tenant("acme")
            fields = [F("name", "Name", "text"), F("email", "Email", "email", required=True),
                      F("kind", "What is this about?", "select", options=["Quote", "Complaint"]),
                      F("budget", "Budget", "text", required=True, show_if={"key": "kind", "op": "eq", "value": "Quote"}),
                      F("order", "Order number", "text", required=True, show_if={"key": "kind", "op": "eq", "value": "Complaint"}),
                      F("why", "Anything else?", "textarea", show_if={"key": "order", "op": "filled"})]
            async with _client(a) as c:
                bad = lambda fl: c.post("/owner/forms", json={"name": "x", "fields": fl})
                assert (await bad([F("email", "E", "email"), F("a", "A", "text", show_if={"key": "later", "op": "eq", "value": "x"}), F("later", "L", "text")])).status_code == 400   # must reference an EARLIER field
                assert (await bad([F("email", "E", "email"), F("a", "A", "text", show_if={"key": "email", "op": "regex", "value": "x"})])).status_code == 400
                assert (await bad([F("email", "E", "email", points=3, correct=["x"])])).status_code == 400                     # scoring is quiz-only
                fid = (await c.post("/owner/forms", json={"name": "Contact", "fields": fields})).json()["id"]
            async with _pub() as p:
                u = f"/api/v1/forms/{fid}/submit"
                # Quote path: budget required, order hidden (not required, not stored)
                r = await p.post(u, json={"email": "a@x.co", "kind": "Quote", "order": "SNEAKY"})
                assert r.status_code == 422 and "Budget" in r.json()["message"]
                ok = await p.post(u, json={"email": "a@x.co", "kind": "Quote", "budget": "5k", "order": "SNEAKY", "why": "ignored"})
                assert ok.status_code == 200
                # Complaint path: order required, budget hidden
                assert (await p.post(u, json={"email": "b@x.co", "kind": "Complaint"})).status_code == 422
                assert (await p.post(u, json={"email": "b@x.co", "kind": "Complaint", "order": "A1", "budget": "ignored", "why": "late"})).status_code == 200
                lead = [r["message"] for r in await (await _pool_rows())]
                q = next(m for m in lead if "5k" in m)
                assert "SNEAKY" not in q and "ignored" not in q                      # hidden answers never stored
                cm = next(m for m in lead if "A1" in m)
                assert "late" in cm and "Budget" not in cm
                js = (await p.get(f"/api/v1/forms/{fid}/embed.js")).text
                assert "show_if" in js and "update()" in js
        finally:
            _reset()
    asyncio.run(run())


async def _pool_rows():
    from app import db

    async def rows():
        return await db.pool().fetch("SELECT * FROM leads ORDER BY created_at")
    return rows()


def test_survey_and_quiz_results_scoring_and_no_answer_leak(monkeypatch):
    _no_limits(monkeypatch)
    async def run():
        pool = await _pool()
        try:
            a, b = await _tenant("acme"), await _tenant("other", "pk2")
            quiz = [F("email", "Email", "email"), F("capital", "Capital of NZ?", "select", options=["Auckland", "Wellington"], correct=["Wellington"], points=2, required=True),
                    F("sky", "Is the sky blue?", "checkbox", correct=["yes"], points=1),
                    F("why", "Why?", "textarea", show_if={"key": "sky", "op": "eq", "value": "yes"})]
            survey = [F("rate", "How did we do?", "rating", required=True), F("again", "Use us again?", "select", options=["Yes", "No"]),
                      F("note", "Comments", "textarea")]
            async with _client(a) as c:
                assert (await c.post("/owner/forms", json={"name": "q", "kind": "quiz", "fields": [F("a", "A", "text")]})).status_code == 400   # no scored question
                qid = (await c.post("/owner/forms", json={"name": "NZ quiz", "kind": "quiz", "pass_mark": 3, "fields": quiz})).json()["id"]
                sid = (await c.post("/owner/forms", json={"name": "Feedback", "kind": "survey", "fields": survey})).json()["id"]    # anonymous: no email needed
            async with _pub() as p:
                pub = (await p.get(f"/api/v1/forms/{qid}")).json()
                assert "correct" not in str(pub) and "points" not in str(pub) and pub["kind"] == "quiz"        # answers never leave the server
                r1 = (await p.post(f"/api/v1/forms/{qid}/submit", json={"capital": "Wellington", "sky": True, "email": "q@x.co"})).json()
                assert (r1["score"], r1["max_score"], r1["passed"]) == (3, 3, True)
                r2 = (await p.post(f"/api/v1/forms/{qid}/submit", json={"capital": "Auckland", "sky": True})).json()
                assert (r2["score"], r2["passed"]) == (1, False)
                assert (await p.post(f"/api/v1/forms/{qid}/submit", json={"capital": "Napier"})).status_code == 422       # not one of the choices
                for rate, again in (("5", "Yes"), ("3", "No"), ("4", "Yes")):
                    assert (await p.post(f"/api/v1/forms/{sid}/submit", json={"rate": rate, "again": again})).status_code == 200
                assert (await p.post(f"/api/v1/forms/{sid}/submit", json={"rate": "9"})).status_code == 422
                assert (await p.post(f"/api/v1/forms/{sid}/submit", json={"again": "Yes"})).status_code == 422             # rating required
            # anonymous survey answers are not enquiries; the quiz taker who gave an email is
            assert await pool.fetchval("SELECT count(*) FROM leads WHERE tenant_id=$1", a) == 1
            async with _client(a) as c:
                res = (await c.get(f"/owner/forms/{sid}/results")).json()
                assert res["responses"] == 3
                rq = {q["key"]: q for q in res["questions"]}
                assert rq["rate"]["average"] == 4.0 and rq["rate"]["counts"]["5"] == 1 and rq["again"]["counts"] == {"Yes": 2, "No": 1}
                qres = (await c.get(f"/owner/forms/{qid}/results")).json()
                assert qres["responses"] == 2 and qres["average_score"] == 2.0 and qres["max_score"] == 3 and qres["pass_rate"] == 50.0
            async with _client(b) as c:
                assert (await c.get(f"/owner/forms/{sid}/results")).status_code == 404                                  # other business
        finally:
            _reset()
    asyncio.run(run())
