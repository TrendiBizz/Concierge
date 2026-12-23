"""Licence expiry must warn before it takes the demo and inbound chain down (2026-12-20)."""

import importlib.util
import pathlib

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "vps" / "healthcheck.py"
_spec = importlib.util.spec_from_file_location("concierge_healthcheck_licences", SCRIPT)
healthcheck = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(healthcheck)


def test_a_licence_inside_the_warning_window_warns_with_its_slug_and_days():
    result = healthcheck.licence_expiry_result([
        ("acme", "2027-01-02 09:00", 5),
        ("other", "2027-02-19 21:00", 30),
    ], warn_days=14)
    assert result["status"] == "warn"
    assert result["check"] == "licence:expiry"
    assert "acme in 5d" in result["detail"]


def test_an_expired_licence_fails():
    result = healthcheck.licence_expiry_result([("acme", "2026-12-19 22:09", 0)], warn_days=14)
    assert result["status"] == "fail"
    assert "acme expired" in result["detail"]


def test_far_from_expiry_is_ok():
    result = healthcheck.licence_expiry_result([
        ("acme", "2027-01-19 21:07", 30),
        ("pukeko-construction", "2027-01-19 21:07", 30),
    ], warn_days=14)
    assert result["status"] == "ok"
    assert "2 licensed tenants" in result["detail"]


def test_check_reads_psql_rows(monkeypatch):
    monkeypatch.setattr(healthcheck, "run", lambda *a, **k: (0, "acme|2027-01-02 09:00|5\n"))
    results = healthcheck.check_licence_expiry()
    assert results[0]["status"] == "warn"
    assert "acme" in results[0]["detail"]
