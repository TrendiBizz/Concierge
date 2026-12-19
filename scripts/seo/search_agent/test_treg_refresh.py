"""Cap / stop / no-replay logic for treg_refresh, with treg mocked (no network, no spend).

Run: <venv>/python scripts/seo/search_agent/test_treg_refresh.py
"""
import gzip, json, pathlib, tempfile, unittest
import csv as _csv

import treg_refresh as tr

K = lambda i: f"nz|en|10|term {i}"


def good(req):
    return dict(ok=True, status=200, charged_micro=480, served_by="crawl4ai", error="",
                organic=[dict(title=req["q"], link="https://stackexchange.com/q/" + req["q"].replace(" ", "-"),
                              displayedLink="stackexchange.com", snippet="s", position=1, sitelinks=[])])


def bad(req):
    return dict(ok=False, status=429, charged_micro=0, served_by="", error="429", organic=[])


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = pathlib.Path(self.tmp.name)
        self.log = self.cache / "treg-refresh-log.json"
        self.keys = [K(i) for i in range(1000)]

    def tearDown(self):
        self.tmp.cleanup()

    def go(self, fn, **kw):
        n = {"calls": 0}

        def counted(req):
            n["calls"] += 1
            return fn(req)

        s = tr.run(keys=self.keys, call_fn=counted, balance_fn=lambda: 7_172_257, cache_dir=self.cache,
                   log_path=self.log, today="2026-12-19", workers=1, **kw)
        s["_calls"] = n["calls"]
        return s

    def test_hard_cap_and_batches(self):
        s = self.go(good)
        self.assertEqual(s["calls"], tr.HARD_CAP)          # 800, never more
        self.assertEqual(s["_calls"], 800)
        self.assertEqual(s["calls"], 800)
        self.assertEqual(len(s["batches"]), 20)            # 40 + 19*40
        self.assertEqual(s["stopped"], "done")
        self.assertEqual(s["charged_micro"], 800 * 480)
        with gzip.open(s["cache_file"], "rt") as h:
            d = json.load(h)
        self.assertEqual(len(d), 800)
        self.assertEqual(set(d[next(iter(d))]), {"organic"})
        self.assertEqual(d[K(0)]["organic"][0]["link"], "https://stackexchange.com/q/term-0")

    def test_first_batch_zero_success_stops_immediately(self):
        s = self.go(bad)
        self.assertEqual(s["calls"], tr.FIRST_BATCH)       # 40 then stop
        self.assertEqual(s["_calls"], 40)
        self.assertEqual(s["stopped"], "first-batch-zero-success")
        self.assertEqual(s["charged_micro"], 0)
        self.assertEqual(s["cache_file"], "")

    def test_fail_rate_above_10pct_stops_next_batch(self):
        calls = {"n": 0}

        def flaky(req):
            calls["n"] += 1
            return good(req) if calls["n"] % 4 else bad(req)   # 25% fail

        s = tr.run(keys=self.keys, call_fn=flaky, balance_fn=lambda: 7_172_257, cache_dir=self.cache,
                   log_path=self.log, today="2026-12-19", workers=1)
        self.assertEqual(s["calls"], tr.FIRST_BATCH)
        self.assertEqual(s["stopped"], "fail-rate")
        self.assertEqual(s["ok"], 30)

    def test_ten_pct_fail_continues(self):
        calls = {"n": 0}

        def mostly_ok(req):
            calls["n"] += 1
            return good(req) if calls["n"] % 10 else bad(req)  # 10% fail < 20%

        s = tr.run(keys=self.keys, call_fn=mostly_ok, balance_fn=lambda: 7_172_257, cache_dir=self.cache,
                   log_path=self.log, today="2026-12-19", workers=1, cap=80)
        self.assertEqual(s["calls"], 80)
        self.assertEqual(s["stopped"], "done")

    def test_wallet_floor_blocks_spend(self):
        # only 1,000,600 micro left: 40 calls (24,000) would dip below the 1,000,000 floor -> zero calls
        s = tr.run(keys=self.keys, call_fn=good, balance_fn=lambda: 1_000_600, cache_dir=self.cache,
                   log_path=self.log, today="2026-12-19", workers=1)
        self.assertEqual(s["calls"], 0)
        self.assertEqual(s["stopped"], "wallet-floor")
        self.assertFalse(self.log.exists())

    def test_no_replay_across_runs(self):
        s1 = self.go(good, cap=40)
        self.assertEqual(s1["calls"], 40)
        s2 = self.go(good, cap=40)
        self.assertEqual(s2["candidates"], 960)             # 1000 - 40 filled
        self.assertEqual(s2["calls"], 40)
        log = json.loads(self.log.read_text())
        self.assertEqual(len([k for k, v in log["keys"].items() if v["ok"]]), 80)
        s3 = self.go(good, cap=5)
        first = next(iter(s3["results"]))
        self.assertNotIn(first, {K(i) for i in range(80)})

    def test_charged_empty_is_not_retried(self):
        def charged_empty(req):
            return dict(ok=False, status=200, charged_micro=480, served_by="crawl4ai", error="empty", organic=[])

        s = self.go(charged_empty, cap=40)
        self.assertEqual(s["stopped"], "first-batch-zero-success")
        log = json.loads(self.log.read_text())
        self.assertEqual(len(tr.candidates(self.keys, log)), 960)

    def test_dry_run_spends_nothing(self):
        s = tr.run(keys=self.keys, call_fn=good, balance_fn=lambda: 7_172_257, cache_dir=self.cache,
                   log_path=self.log, today="2026-12-19", dry=True)
        self.assertEqual(s["calls"], 0)
        self.assertEqual(s["stopped"], "dry-run")
        self.assertEqual(s["projected_micro"], 800 * 600)
        self.assertFalse(self.log.exists())

    def test_normalize_maps_treg_rows(self):
        rows = [dict(title="T", url="https://stackexchange.com/x", displayed_url="stackexchange.com › x",
                     snippet="s", position=1, position_absolute=2, date="16 Nov 2026"),
                dict(title="U", url="https://wordpress.org/y", snippet="s", position=None, position_absolute=3)]
        out = tr.normalize(rows)
        self.assertEqual([o["position"] for o in out], [1, 3])
        self.assertEqual(out[0]["link"], "https://stackexchange.com/x")
        self.assertEqual(out[0]["displayedLink"], "stackexchange.com › x")
        self.assertEqual(out[0]["date"], "16 Nov 2026")
        self.assertNotIn("date", out[1])

    def test_market_map_and_request(self):
        self.assertEqual(tr.request_for("uk|en|10|seo"), {"q": "seo", "country": "GB", "language": "en", "limit": 10})
        self.assertEqual(tr.request_for("au|en|10|seo")["country"], "AU")
        self.assertEqual(tr.request_for("nz|en|10|seo")["country"], "NZ")
        self.assertEqual(tr.request_for("us|en|10|seo")["country"], "US")
        self.assertEqual(tr.request_for("de|en|10|seo")["country"], "DE")
        # global rows were cached under 'nogl' by freekeys._ck() and omit country (route default 'us')
        self.assertEqual(tr.request_for("nogl|en|10|seo"), {"q": "seo", "language": "en", "limit": 10})
        self.assertNotIn("country", tr.request_for("nogl|en|10|seo"))
        self.assertIsNone(tr.request_for("bad-key"))

    def test_terms_keys_cover_every_market_worldwide(self):
        rows = [("seo agency", "global"), ("seo agency", "nz"), ("seo agency", "us"),
                ("seo agency", "au"), ("seo agency", "uk"), ("seo agency", "de"),
                ("SEO Agency", "uk"), ("after hours answering service", "de")]
        f = self.cache / "terms.csv"
        with open(f, "w", newline="") as h:
            w = _csv.writer(h); w.writerow(["term", "market"]); w.writerows(rows)
        keys = tr.terms_keys(f)
        self.assertEqual(keys, sorted([
            "nogl|en|10|seo agency", "nz|en|10|seo agency", "us|en|10|seo agency",
            "au|en|10|seo agency", "gb|en|10|seo agency", "de|en|10|seo agency",
            "de|en|10|after hours answering service"]))
        self.assertEqual(tr.terms_keys(self.cache / "missing.csv"), [])
        self.assertEqual(tr.HARD_CAP, 800)

    def test_treg_call_reads_routing_meta_from_result_block(self):
        """Regression: outcome/served_by/charged live in result._treg, http_status in top _treg."""
        import subprocess
        from unittest import mock
        payload = {"_treg": {"http_status": 200, "call_id": "x", "charged_micro": 480},
                   "result": {"_treg": {"served_by": "crawl4ai.google.serp.organic", "provider": "crawl4ai", "outcome": "hit"},
                              "output": {"results": [{"title": "T", "url": "https://stackexchange.com/q",
                                                      "displayed_url": "stackexchange.com", "snippet": "s", "position": 1}]}}}
        cp = subprocess.CompletedProcess([], 0, stdout=json.dumps(payload), stderr="")
        with mock.patch.object(tr.subprocess, "run", return_value=cp):
            o = tr.treg_call({"q": "x", "country": "NZ", "language": "en", "limit": 10})
        self.assertTrue(o["ok"]); self.assertEqual(o["charged_micro"], 480); self.assertEqual(o["status"], 200)
        self.assertEqual(o["served_by"], "crawl4ai.google.serp.organic"); self.assertEqual(o["organic"][0]["link"], "https://stackexchange.com/q")
        err = subprocess.CompletedProcess([], 1, stdout=json.dumps({"_treg": {"http_status": 429}, "result": {}}), stderr="")
        with mock.patch.object(tr.subprocess, "run", return_value=err):
            o2 = tr.treg_call({"q": "x"})
        self.assertFalse(o2["ok"]); self.assertEqual(o2["status"], 429); self.assertEqual(o2["charged_micro"], 0)

    def test_discarded_key_may_be_requested_once_more(self):
        log = {"keys": {K(0): dict(ok=False, charged_micro=480, discarded="lost"), K(1): dict(ok=False, charged_micro=480)}}
        self.assertEqual(tr.candidates([K(0), K(1), K(2)], log), [K(0), K(2)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
