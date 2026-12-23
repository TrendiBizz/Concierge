import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FeedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.site = self.tmp / "site"
        (self.site / "news").mkdir(parents=True)
        (self.site / "news" / "demo-story.html").write_text("<html></html>", encoding="utf-8")
        ld = {"@context": "https://schema.org", "@graph": [
            {"@type": "CollectionPage", "@id": "https://trendibizz.com/news#page",
             "dateModified": "2026-12-08"},
            {"@type": "ItemList", "@id": "https://trendibizz.com/news#list",
             "numberOfItems": 1, "itemListElement": [
                 {"@type": "ListItem", "position": 1, "url": "https://trendibizz.com/news/old",
                  "name": "Old"}]}]}
        (self.site / "news" / "index.html").write_text(
            '<h2>News</h2>\n<ul>\n<li><a href="/news/old">Old</a></li>\n</ul>\n'
            f'<p class="fine" data-updated="2026-12-08">Published 8 December 2026. '
            '<a href="/rss.xml">RSS feed</a>.</p>\n'
            f'<script type="application/ld+json">{json.dumps(ld)}</script>\n',
            encoding="utf-8")
        (self.site / "rss.xml").write_text(
            '<?xml version="1.0"?><rss version="2.0"><channel>'
            '<lastBuildDate>Mon, 08 Dec 2026 00:00:00 +0000</lastBuildDate>'
            '<item><title>Old</title></item></channel></rss>', encoding="utf-8")
        (self.site / "sitemap.xml").write_text("<urlset></urlset>", encoding="utf-8")
        self.draft = self.tmp / "blog.md"
        self.draft.write_text(
            "Status: DRAFT needs Jo review\nSlug: demo-story\nTitle: Demo story\n"
            "Description: A short description.\nDate: 2026-12-09\nLede: One line.\n\nBody.\n",
            encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_feeds(self):
        return subprocess.run([sys.executable, str(HERE / "feeds.py"), str(self.draft), str(self.site)],
                              capture_output=True, text=True)

    def test_adds_and_is_idempotent(self):
        r = self.run_feeds()
        self.assertEqual(r.returncode, 0, r.stderr)
        index = (self.site / "news" / "index.html").read_text()
        rss = (self.site / "rss.xml").read_text()
        sitemap = (self.site / "sitemap.xml").read_text()
        self.assertIn("/news/demo-story", index)
        self.assertIn("Demo story", index)
        self.assertIn("demo-story", rss)
        self.assertIn("demo-story", sitemap)
        m = __import__("re").search(r'<script type="application/ld\+json">(.*?)</script>', index, __import__("re").S)
        data = json.loads(m.group(1))
        items = next(g for g in data["@graph"] if g["@type"] == "ItemList")
        self.assertEqual(items["numberOfItems"], 2)
        self.assertEqual(items["itemListElement"][0]["url"], "https://trendibizz.com/news/demo-story")
        self.assertEqual(items["itemListElement"][1]["position"], 2)
        before_index = (self.site / "news" / "index.html").read_text().count("/news/demo-story")
        before_rss = (self.site / "rss.xml").read_text().count("demo-story")
        r2 = self.run_feeds()
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertEqual((self.site / "news" / "index.html").read_text().count("/news/demo-story"), before_index)
        self.assertEqual((self.site / "rss.xml").read_text().count("demo-story"), before_rss)


class BlogTests(unittest.TestCase):
    def test_missing_metadata_falls_back_to_h1(self):
        repo = Path(tempfile.mkdtemp())
        site = repo / "website"
        (site / "news").mkdir(parents=True)
        inventory = repo / "tools" / "a2ui" / "pages.json"
        inventory.parent.mkdir(parents=True)
        inventory.write_text("[]", encoding="utf-8")
        template = Path("/Users/jo/work-staging/concierge-integration/website/news/php2shell-binance-security-2026.html")
        (site / "news" / template.name).write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
        (site / "sitemap.xml").write_text("<urlset></urlset>", encoding="utf-8")
        draft = site / "blog.md"
        draft.write_text(
            "Status: DRAFT needs Jo review\nSource: \"V\"\nChannel: C\nURL: https://x\n\n"
            "# A heading from the draft\n\nThe first paragraph. It has two sentences.\n\n"
            "## What happened\n\nBody.\n", encoding="utf-8")
        r = subprocess.run([sys.executable, str(HERE / "blog.py"), str(draft), str(site)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        page = (site / "news" / "a-heading-from-the-draft.html").read_text(encoding="utf-8")
        self.assertEqual(page.count("<h1>A heading from the draft</h1>"), 1)
        self.assertNotIn("<p># A heading", page)
        self.assertNotIn("en-NZ", page)
        self.assertIn("news/a-heading-from-the-draft.html", inventory.read_text(encoding="utf-8"))
        shutil.rmtree(repo)


class PosterRunTests(unittest.TestCase):
    def test_one_failed_platform_does_not_abort_the_rest(self):
        poster = load("poster")
        tmp = Path(tempfile.mkdtemp())
        day = tmp / "2026-12-09"
        day.mkdir()
        for vid in ("AAAAAAAAAAA", "BBBBBBBBBBB"):
            d = day / vid
            d.mkdir()
            (d / "blog.md").write_text("Status: DRAFT needs Jo review\nTitle: T\n\nBody.\n", encoding="utf-8")
        (day / "approved.json").write_text(json.dumps([
            {"id": v, "platforms": ["blog"], "approved_by": "Jo", "approved_at": "2026-12-09T08:00:00+13:00"}
            for v in ("AAAAAAAAAAA", "BBBBBBBBBBB")]), encoding="utf-8")
        old = (poster.ROOT, poster.LEDGER, poster.live, poster.load_env, poster.publish)
        calls = []
        poster.ROOT, poster.LEDGER, poster.live = str(tmp), str(tmp / "posted.json"), True
        poster.load_env = lambda: None
        def fake(plat, text, item, d):
            calls.append(item["id"])
            if item["id"] == "AAAAAAAAAAA":
                raise SystemExit("simulated failure")
            return "receipt:" + item["id"]
        poster.publish = fake
        try:
            with self.assertRaises(SystemExit):
                poster.main()
        finally:
            poster.ROOT, poster.LEDGER, poster.live, poster.load_env, poster.publish = old
            shutil.rmtree(tmp)
        self.assertEqual(calls, ["AAAAAAAAAAA", "BBBBBBBBBBB"])


class ChannelTests(unittest.TestCase):
    def test_offbrief_is_kept_but_scoped(self):
        fetch = load("fetch")
        with tempfile.TemporaryDirectory() as d:
            Path(d, "channels.txt").write_text(
                "sec UC12345678901234567890 security\nprod UC09876543210987654321 off-brief\n",
                encoding="utf-8")
            old = fetch.D
            fetch.D = d
            try:
                rows = fetch.parse_channels()
            finally:
                fetch.D = old
        self.assertEqual(rows[0][2], "security")
        self.assertEqual(rows[1][2], "off-brief")


class ApprovalTests(unittest.TestCase):
    def test_poster_rejects_non_draft(self):
        poster = load("poster")
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write("Not a draft\n")
            name = f.name
        try:
            self.assertIsNone(poster.body(name))
        finally:
            os.unlink(name)

    def test_poster_strips_all_frontmatter(self):
        poster = load("poster")
        text = ("Status: DRAFT needs Jo review\nSource: \"Video\"\nChannel: DefensivePodcasts\n"
                "URL: https://www.youtube.com/watch?v=x\n\nThe real post body.\n")
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write(text)
            name = f.name
        try:
            self.assertEqual(poster.body(name), "The real post body.\n")
        finally:
            os.unlink(name)


if __name__ == "__main__":
    unittest.main()
