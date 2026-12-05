import json, time
from datetime import datetime
import fresh_questions_check as c


def _job(tmp, **kw):
    j = {"name": "trendi-fresh-questions", "enabled": True, "last_status": "ok",
         "last_run_at": datetime.now().astimezone().isoformat()}
    j.update(kw)
    p = tmp / "jobs.json"
    p.write_text(json.dumps({"jobs": [j]}))
    return p


def test_stale_run_flagged(tmp_path):
    old = datetime.fromtimestamp(time.time() - 20 * 3600).astimezone().isoformat()
    p = _job(tmp_path, last_run_at=old)
    assert any("last run" in x for x in c.check(p, tmp_path))


def test_paused_and_failed_flagged(tmp_path):
    p = _job(tmp_path, enabled=False, last_status="error")
    out = " ".join(c.check(p, tmp_path))
    assert "paused" in out and "last_status=error" in out


def test_missing_job(tmp_path):
    (tmp_path / "jobs.json").write_text('{"jobs": []}')
    assert c.check(tmp_path / "jobs.json", tmp_path) == ["job trendi-fresh-questions missing"]
