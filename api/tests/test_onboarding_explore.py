"""Onboarding 'more you can switch on': done comes from real data, US-only items hidden elsewhere, and the list cannot drift from the Studio menu."""
import asyncio
import re
from pathlib import Path

import pytest

from app import onboarding_explore as ox
from tests.test_crm_owner_tools import DSN, _client, _pool, _reset, _tenant

SRC = Path(__file__).resolve().parents[2] / "web" / "portal" / "src"
# every feature built in the 2026-12-05 GoHighLevel gap work: each must be offered during onboarding
NEW_FEATURE_TABS = {"workflows", "contracts", "voicemaildrops", "a2p", "giftcards", "newsletters", "whatsapp", "addons", "reviews", "invoices"}


def test_every_new_feature_is_offered_and_points_at_a_real_screen_with_help():
    menu = set(re.findall(r"\{tab: '([a-z0-9]+)', label:", (SRC / "App.tsx").read_text()))
    help_tabs = set(re.findall(r"tab: '([a-z0-9]+)'", (SRC / "helpContent.ts").read_text())) | \
        set(re.findall(r"^  ([a-z0-9]+): \{$", (SRC / "TabGuideDrawer.tsx").read_text(), re.M))
    offered = {f[3] for f in ox.FEATURES}
    assert NEW_FEATURE_TABS <= offered, f"not in onboarding: {sorted(NEW_FEATURE_TABS - offered)}"
    assert offered <= menu, f"onboarding points at a missing screen: {sorted(offered - menu)}"
    assert offered <= help_tabs, f"no help article for: {sorted(offered - help_tabs)}"
    assert len({f[0] for f in ox.FEATURES}) == len(ox.FEATURES)


@pytest.mark.skipif(not DSN, reason="needs TEST_DATABASE_URL (a real Postgres)")
def test_done_reflects_real_use_and_a2p_only_for_us():
    async def run():
        pool = await _pool()
        try:
            a = await _tenant("acme")
            await pool.execute("UPDATE tenants SET timezone='Pacific/Auckland' WHERE id=$1", a)
            async with _client(a) as c:
                d = (await c.get("/owner/onboarding/explore")).json()
                keys = {i["key"]: i for i in d["items"]}
                assert "a2p" not in keys                                                     # NZ business: US registration not offered
                assert d["done"] == 0 and all(not i["done"] for i in d["items"]) and {"workflows", "contracts", "whatsapp", "addons", "newsletters"} <= set(keys)
                await c.post("/owner/workflows", json={"name": "w", "trigger": "lead_created", "actions": [{"type": "task", "text": "call them"}]})
                await c.post("/owner/contracts", json={"title": "T", "signer_name": "Ann", "body": "x" * 30})
                await c.post("/owner/gift-cards", json={"amount_cents": 1000})
                await c.put("/owner/reviews/settings", json={"mode": "draft"})
                keys = {i["key"]: i for i in (await c.get("/owner/onboarding/explore")).json()["items"]}
                assert [k for k, i in keys.items() if i["done"]] == ["workflows", "reviews", "contracts", "giftcards"]
                await pool.execute("UPDATE tenants SET timezone='America/New_York', default_country_code='1' WHERE id=$1", a)
                assert "a2p" in {i["key"] for i in (await c.get("/owner/onboarding/explore")).json()["items"]}
            b = await _tenant("other", "pk2")
            async with _client(b) as c:
                assert (await c.get("/owner/onboarding/explore")).json()["done"] == 0        # another business's use does not count
        finally:
            _reset()
            await pool.close()
    asyncio.run(run())
