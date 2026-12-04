"""Every screen in the Studio menu must have a help article, so no new tab ships without help."""
import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "web" / "portal" / "src"


def test_every_menu_screen_has_a_help_article():
    menu = set(re.findall(r"\{tab: '([a-z]+)', label:", (SRC / "App.tsx").read_text()))
    old = set(re.findall(r"^  ([a-z]+): \{$", (SRC / "TabGuideDrawer.tsx").read_text(), re.M))
    new = set(re.findall(r"tab: '([a-z]+)'", (SRC / "helpContent.ts").read_text()))
    assert len(menu) >= 20, "menu not found: the pattern in this test is stale"
    assert not menu - old - new, f"screens with no help article: {sorted(menu - old - new)}"


def test_launchpad_items_point_at_real_screens():
    text = (SRC / "HelpCentre.tsx").read_text()
    menu = set(re.findall(r"\{tab: '([a-z]+)', label:", (SRC / "App.tsx").read_text()))
    targets = set(re.findall(r"tab: '([a-z:]+)'\}", text))
    assert targets and all(t in menu or t.startswith("help:") for t in targets), targets - menu
