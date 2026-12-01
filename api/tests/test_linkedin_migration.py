"""The trendi-nz posts must be captured before the page merge deletes them."""
import json
from pathlib import Path

POSTS = Path(__file__).resolve().parents[2] / "marketing/linkedin/trendi-nz-posts.json"


def test_all_ten_posts_are_captured_with_unique_text_and_within_the_app_limit():
    posts = json.loads(POSTS.read_text(encoding="utf-8"))
    assert len(posts) == 10
    assert len({post["text"] for post in posts}) == 10, "duplicate text must be resolved before replay"
    for post in posts:
        assert 0 < len(post["text"]) <= 10000
        assert post["url"].startswith("https://www.linkedin.com/posts/trendi-nz_")
        assert post["published_at"]


def test_the_dates_are_in_the_expected_window():
    posts = json.loads(POSTS.read_text(encoding="utf-8"))
    dates = sorted(post["published_at"][:10] for post in posts)
    assert dates[0] == "2026-10-29"
    assert dates[-1] == "2026-11-29"
