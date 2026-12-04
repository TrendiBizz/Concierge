"""Pukeko is a separate business (Jo, 2026-12-04): never in demo data, customer-facing UI, website or video/promo sources."""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
PATHS = ["api/app/demo_data.py", "api/static", "web/portal/src", "website"]
SUFFIXES = {".py", ".html", ".js", ".ts", ".tsx", ".css", ".json", ".md", ".svg"}


def test_no_pukeko_in_customer_facing_or_demo_sources():
    hits = []
    for rel in PATHS:
        p = ROOT / rel
        files = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file() and f.suffix in SUFFIXES and "node_modules" not in f.parts] if p.exists() else []
        hits += [str(f.relative_to(ROOT)) for f in files if "pukeko" in f.read_text(errors="ignore").lower()]
    assert not hits, f"Pukeko must not appear in demo/promo/customer-facing files: {hits}"
