import time, growth_alert as g

def test_outage_is_detected():
    out = g.problems(now=time.time() + 30 * 3600)
    assert any("scheduler silent" in x for x in out) and any("did not run" in x for x in out)
