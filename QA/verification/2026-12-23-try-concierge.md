# Try Concierge on your own website (2026-12-23)

**Why:** visitors saw only a scripted example, and the trial asks for an email code, business details and a password first.
**Built:** `/try-concierge`, `website/tools/try-concierge.js`, `api/app/try_site.py`, `POST /api/try-concierge`. It reads up to four pages of one public site and answers one question. It writes nothing to the database.
**Limits:** 10 questions an hour per visitor and 300 answers a day in total. Both are held in memory and reset when the API restarts.
**Safety:** reuses the site-tool fetcher (public addresses only, redirects re-checked). A host that resolves to loopback was refused. Answers are inserted as text, never HTML.
**Proof:** `api/tests/test_try_site.py`. Chrome at 1280px and 390px, with the API reply faked: no overflow or script errors. The fetcher read two real sites in under a second each.
**Analytics:** `ga.js` skips automated browsers and any browser opened once with `?internal=1`.
