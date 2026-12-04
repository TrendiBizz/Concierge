"""Guards for the Studio's look and the moments worth celebrating.

The product was a centred grey column with a flat list of links — accurate and completely
uninspiring for a tradesperson deciding whether to trust us with their enquiries. These checks
keep the rebuild from quietly regressing: the shell must own the full width, the navigation must
stay grouped the way trades CRMs group it, and finishing setup must actually celebrate.
"""

import pathlib
import re

SRC = pathlib.Path(__file__).resolve().parents[2] / "web" / "portal" / "src"


def read(name):
    return (SRC / name).read_text()


def test_the_app_is_not_pinned_to_a_narrow_centred_column():
    """The Vite starter's `#root { width: 1126px; margin: 0 auto }` trapped the whole app."""
    css = read("index.css")
    root_rule = re.search(r"#root \{(.*?)\}", css, re.S).group(1)
    assert "1126px" not in root_rule, "the starter width came back"
    assert "width: 100%" in root_rule
    assert "text-align: left" in root_rule
    assert "margin: 0 auto" not in root_rule


def test_the_footer_link_cannot_be_clipped():
    """The first screenshot showed 'Privac' because of the pinned width."""
    app = read("App.tsx")
    assert ".c-brand-sub" in read("shell.css")
    assert "white-space: nowrap" in read("shell.css")
    assert "Powered by" in app and "/privacy" in app


def test_navigation_is_grouped_like_the_tools_our_customers_compare_us_to():
    """GoHighLevel, Jobber and Tradify group by job-to-cash, not by our database tables."""
    app = read("App.tsx")
    groups = re.search(r"const NAV.*?\n  \];", app, re.S).group(0)
    for group in ("Overview", "Customers", "Sales", "Marketing", "Insights", "Settings"):
        assert f"group: '{group}'" in groups, f"missing navigation group: {group}"
    # The words customers use, not our internal names.
    for label in ("Enquiries", "Contacts", "Bookings", "Quotes", "Products", "Reports"):
        assert f"label: '{label}'" in groups


def test_every_navigation_item_has_an_icon_and_a_colour():
    app = read("App.tsx")
    groups = re.search(r"const NAV.*?\n  \];", app, re.S).group(0)
    assert groups.count("glyph:") == groups.count("tab:"), "every item needs an icon"
    assert Icon_colour_used(app)
    icons = read("icons.tsx")
    for name in ("home", "chat", "users", "calendar", "quote", "box", "chart", "shield"):
        assert name in icons, f"missing icon: {name}"


def Icon_colour_used(app):
    return 'colour={group.colour}' in app


def test_finishing_setup_celebrates_and_the_burst_respects_reduced_motion():
    app = read("App.tsx")
    assert "celebrateOnce(brand.name)" in app, "finishing setup must fire the confetti"
    celebrate = read("celebrate.tsx")
    assert "prefers-reduced-motion" in celebrate, "a celebration must not make anyone motion-sick"
    assert "canvas.remove()" in celebrate, "the overlay must clean itself up"


def test_the_permissions_page_still_exists_for_later_changes():
    """It is not deleted and not prominent: it lives under Settings, folded away by default."""
    app = read("App.tsx")
    assert "import('./Permissions')" in app, "the page must stay available for changes"
    assert "{tab: 'permissions', label: 'Channels and permissions'" in app
    assert "function ChannelAsk" in app


def test_greeting_is_taken_from_the_clock_not_a_hard_coded_string():
    app = read("App.tsx")
    assert "' — ' + greeting()" in app
    assert "good morning')" not in app


def test_a_customer_who_grants_nothing_still_gets_the_celebration():
    """Permissions are optional by design: many businesses will authorise none of them.

    The celebration must hang off pressing Continue, not off a full set of ticks. Before this,
    a customer who declined every permission finished onboarding with no confetti at all.
    """
    app = read("App.tsx")
    # the celebration hangs off finishing setup, not off a full set of permission ticks
    assert ("onDone={() => { setNeedsSetup(false); setLaunched(true); celebrateOnce(brand.name); "
            "setTab('home'); }}") in app
    # and every channel can still be declined without blocking the workspace
    assert "if (!missing.length) return null;" in app, "no ask once the channel is allowed"


def test_every_page_is_full_width_not_a_narrow_centred_column():
    """Pages carried their own `maxWidth: 1040, margin: 0 auto` wrappers after the shell was fixed."""
    offenders = []
    for page in SRC.glob("*.tsx"):
        source = page.read_text()
        if "maxWidth: 1040" in source:
            offenders.append(page.name)
    assert not offenders, f"pages still pinning themselves to a narrow column: {offenders}"


def test_pages_say_something_encouraging_when_there_is_nothing_yet():
    for page, phrase in {
        "Products.tsx": "No products yet",
        "CrmQuotes.tsx": "that is normal on day one",
        "Engage.tsx": "No drafts yet",
    }.items():
        source = read(page)
        assert "c-empty" in source, f"{page} has a bare empty state"
        assert phrase in source, f"{page} lost its friendly empty-state copy"


def test_a_stale_build_shows_a_message_not_a_blank_page():
    """A deploy replaces hashed chunks; a window opened before it must not go blank.

    Reported on the Social tab: clicking it left an empty dark page with no explanation.
    """
    main = read("main.tsx")
    guard = read("chunkReload.ts")
    assert "vite:preloadError" in main, "a stale chunk must trigger one reload"
    # The one-reload window moved into chunkReload.ts when the guard was shared with the
    # ErrorBoundary (2026-12-04); main.tsx only wires the Vite hook to it.
    assert "sessionStorage" in guard, "and must not reload in a loop"
    boundary = read("ErrorBoundary.tsx")
    assert "getDerivedStateFromError" in boundary
    assert "Reload the page" in boundary


def test_assets_are_cacheable_and_old_chunks_are_not_deleted():
    """Two halves of the same bug: no cache headers, and rsync --delete removing live chunks."""
    api = pathlib.Path(__file__).resolve().parents[1] / "app" / "routers" / "public.py"
    source = api.read_text()
    assert "immutable" in source, "hashed assets should be cached hard"
    deploy = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "vps" / "redeploy-api.sh"
    assert deploy.exists(), "the deploy path must be a script, not a remembered command"
    text = deploy.read_text()
    assert "unified social module ready" in text, "the script must verify the unified social module before it exits"


def test_no_page_reimplements_the_api_helper():
    """Five copies of the fetch helper is how Cloudflare's error page got printed at a customer."""
    offenders = []
    for page in SRC.glob("*.tsx"):
        source = page.read_text()
        if 'Request failed' in source and page.name != 'api.ts':
            offenders.append(page.name)
    assert not offenders, f"pages with their own error handling: {offenders}"
    shared = read("api.ts")
    for status in ("520", "524"):
        assert status in shared
    assert "Nothing was lost" in shared


def test_one_page_heading_each():
    """The hero names the page; a second H1 repeating it looked like a rendering bug."""
    for page in SRC.glob("*.tsx"):
        source = page.read_text()
        for title in ("Social", "Marketing media", "Reports", "Bookings", "Team", "Quotations"):
            assert f"<Heading level={{1}}>{title}</Heading>" not in source, f"{page.name} repeats {title}"


def test_only_the_button_you_pressed_says_it_is_working():
    """Reported: pressing Generate AI image made every other generator look busy too.

    One shared boolean drove all three labels. Each button must key off its own action.
    """
    media = read("Engage.tsx")
    assert "busy ? 'Working…'" not in media, "a shared busy flag is back"
    # Each label must be gated on its own action, not the shared flag. One button has two
    # wordings, so check the gate and the wording separately.
    for kind in ("upload", "delete"):
        assert f"busy === '{kind}'" in media, f"{kind} has no scoped gate"
    for wording in ("Uploading", "Deleting"):
        assert wording in media, f"missing {wording}"


def test_media_can_be_deleted_from_the_page():
    """The API could delete and the page could not, so pictures were undeletable in practice."""
    media = read("Engage.tsx")
    assert "async function removeAsset" in media
    assert "'/owner/media/assets/' + asset.id, 'DELETE'" in media
    assert "'Deleting…'" in media and "Delete" in media, "no per-card delete"
    assert "window.confirm(" in media, "deleting should ask first"


def test_the_media_page_is_an_upload_page_not_a_generator():
    """Reported decision: no branded images, no AI images, no generated video. Upload only."""
    media = read("Engage.tsx")
    assert "Upload your media" in media
    assert "we post what you bring" in media
    # "Template" alone is a CSS property here (gridTemplateColumns), so match generator wording.
    for forbidden in ("Branded image", "AI image", "Generate image", "Showcase —", "Subline",
                      "Before / after"):
        assert forbidden not in media, f"generator wording is back: {forbidden}"


def test_an_uploaded_asset_says_what_it_is():
    media = read("Engage.tsx")
    assert "<Badge label={asset.kind === 'video' ? 'Video' : 'Image'} />" in media
    assert "in Your media below" in media


def test_every_navigation_tab_has_a_page_heading():
    """The hero is the page's only <h1>. Companies and Saved replies had no HERO entry, so those
    two pages rendered with no h1 at all (measured in a live browser, 2026-11-15)."""
    app = read("App.tsx")
    nav = re.search(r"const NAV.*?\n  \];", app, re.S).group(0)
    tabs = set(re.findall(r"\{tab: '([a-z]+)'", nav))
    hero = re.search(r"const HERO.*?\n  \};", app, re.S).group(0)
    titled = set(re.findall(r"^\s{4}([a-z]+): \{title:", hero, re.M))
    missing = sorted(tabs - titled)
    assert not missing, f"no page heading for {missing}: those tabs render without an h1"


def test_every_hook_is_declared_before_the_signed_out_return():
    """A hook after `if (!token) return` changes the hook count when an invitation sets the
    token, and React then throws #310 "Rendered more hooks than during the previous render".
    Measured live 2026-11-15: every new owner's first screen after clicking the invite link was
    the error boundary."""
    app = read("App.tsx")
    shell = app.split("function Shell()", 1)[1]
    guard = shell.index("if (!token) {")
    hooks_after = re.findall(r"\b(useState|useEffect|useMemo|useRef|useCallback)\b", shell[guard:])
    assert not hooks_after, (
        f"hooks declared after the signed-out return: {sorted(set(hooks_after))} — "
        "moving one below it crashes the invitation sign-in with React #310")


def test_the_folded_settings_group_opens_on_the_first_click():
    """The visible state is `folded[group] ?? isSettings`, so toggling `!current[name]` computed
    !undefined = true for Settings and the first click did nothing at all — measured live
    2026-11-15: Setup, Channels and permissions, Team, Your CRM and Saved replies were unreachable
    until the header was clicked twice."""
    app = read("App.tsx")
    assert "const toggleGroup = (name: string, hidden: boolean)" in app, (
        "toggleGroup must know the effective state, not only the stored one")
    assert "const next = {...current, [name]: !hidden}" in app
    assert "onClick={() => toggleGroup(group.group, hidden)}" in app, (
        "the header must pass the state it is actually rendering")


def test_the_shell_has_no_horizontal_scroll_on_a_phone():
    """Measured live 2026-11-15 at a 390px viewport: the document was 435px wide on every tab
    (45px of sideways scroll) and the sidebar kept a fixed 217px column. The narrow layout must
    hold one column and turn the navigation into a strip instead of hiding it."""
    css = read("shell.css")
    narrow = re.search(r"@media \(max-width: 900px\) \{(.*?)\n\}", css, re.S).group(1)
    assert "grid-template-columns: minmax(0, 1fr) !important" in narrow
    assert '"brand" "topbar" "nav" "content"' in narrow
    assert ".c-nav" in narrow and "display: none" not in narrow
    # Jo 2026-11-27: the wrapped nav + topbar took 540px of an 844px phone. They are now one
    # swipeable row each (tested in test_phone_topbar_and_nav_do_not_stick_over_content).
    assert "overflow-x: auto" in narrow, "the phone navigation must stay reachable by swiping"
    assert "display: none" not in narrow


def test_phone_topbar_and_nav_do_not_stick_over_content():
    """Reported on iPhone 2026-11-27: both .c-topbar and .c-nav kept desktop `position: sticky;
    top: 0` on phones (with .c-nav transparent), so scrolling stacked topbar + nav + Pause card +
    hero text on top of each other. On narrow viewports both must return to normal flow, .c-nav
    must keep an opaque background, and .c-nav-group must wrap within 100% width."""
    css = read("shell.css")
    narrow = re.search(r"@media \(max-width: 900px\) \{(.*?)\n\}", css, re.S).group(1)
    topbar = re.search(r"\.c-topbar \{(.*?)\}", narrow, re.S)
    nav = re.search(r"\.c-nav \{(.*?)\}", narrow, re.S)
    group = re.search(r"\.c-nav-group \{(.*?)\}", narrow, re.S)
    assert topbar and "position: static" in topbar.group(1), ".c-topbar must unstick on phones"
    assert nav and "position: static" in nav.group(1), ".c-nav must unstick on phones"
    assert "background: var(--c-page)" in nav.group(1), ".c-nav must not be transparent on phones"
    assert group and "flex-direction: row" in group.group(1) and "flex-wrap: nowrap" in group.group(1), (
        ".c-nav-group must lay out in one horizontal row"
    )
    # Jo 2026-11-27: wrapped chrome used 540px of an 844px phone before any content showed.
    assert "flex-wrap: nowrap" in nav.group(1) and "overflow-x: auto" in nav.group(1), (
        ".c-nav must be one horizontally scrolling row on phones"
    )
    assert "flex-wrap: nowrap" in topbar.group(1) and "overflow-x: auto" in topbar.group(1), (
        ".c-topbar must be one horizontally scrolling row on phones"
    )
