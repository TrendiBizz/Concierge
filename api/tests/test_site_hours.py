"""Opening hours come from the customer's own site, not from them ticking boxes."""
from app.site_hours import extract


def test_json_ld_specification():
    html = """<script type="application/ld+json">
    {"@type":"LocalBusiness","openingHoursSpecification":[
      {"dayOfWeek":["Monday","Tuesday","Wednesday","Thursday","Friday"],
       "opens":"07:00","closes":"17:00"}]}</script>"""
    assert extract(html) == {d: [["07:00", "17:00"]] for d in ("mon", "tue", "wed", "thu", "fri")}


def test_json_ld_opening_hours_line():
    html = """<script type="application/ld+json">
    {"@type":"LocalBusiness","openingHours":"Mo-Fr 07:30-17:00"}</script>"""
    assert extract(html)["fri"] == [["07:30", "17:00"]]
    assert set(extract(html)) == {"mon", "tue", "wed", "thu", "fri"}


def test_text_hours_are_read():
    html = "<p>Opening hours: Monday to Friday 7am-5pm. Saturday 9am-12pm.</p>"
    hours = extract(html)
    assert hours["mon"] == [["07:00", "17:00"]]
    assert hours["sat"] == [["09:00", "12:00"]]
    assert "sun" not in hours


def test_unclear_text_is_not_guessed():
    assert extract("<p>We are open late and on weekends.</p>") == {}


def test_reversed_or_impossible_times_are_dropped():
    html = """<script type="application/ld+json">
    {"openingHoursSpecification":[{"dayOfWeek":"Monday","opens":"17:00","closes":"09:00"}]}</script>"""
    assert extract(html) == {}
    assert extract("<p>Monday 25:00-26:00</p>") == {}


def test_suggest_hours_reads_the_tenant_site(monkeypatch):
    """The endpoint's read path returns the site's hours, not a title or a guess."""
    import asyncio

    from app import brand_from_site

    html = """<script type="application/ld+json">
    {"openingHoursSpecification":[{"dayOfWeek":"Monday","opens":"08:00","closes":"16:30"}]}</script>"""

    async def fake_read(_url):
        return html, "acme.test", None

    monkeypatch.setattr(brand_from_site, "_read_site", fake_read)
    result = asyncio.run(brand_from_site.suggest_hours("https://acme.test"))
    assert result["host"] == "acme.test"
    assert result["business_hours"] == {"mon": [["08:00", "16:30"]]}
