# Chief re-verification 3 — abort isolation and bullet rendering

From: T3 Code, 2026-12-09 NZDT.
Do not post, send, deploy, delete or spend. Read-only.

Your pass 2 closed all four blog failures and found two more:

1. A failing blog item still aborted the whole approved run (`failures` was created but never
   used; no try/except around `publish()`).
2. Markdown `- ` bullet lists were published as one run-on paragraph with literal dashes.

## Fixed

- `poster.py` now wraps each platform publish in `try/except (SystemExit, Exception)`, records
  the key in `failures`, continues to the next item, and exits 1 at the end if anything failed.
- `blog.py` emits `<ul><li>…</li></ul>` for a block whose lines all start with `- `.
- `draftmeta.py` trims a derived description at a word boundary instead of mid-word.
- Regression test added for abort isolation; suite is now 6 tests.

## Verify

1. `python3 tools/hermes/youtube-security-digest/test_tools.py` — expect 6 tests, OK.
2. Reproduce the abort case yourself (monkeypatch `poster.publish`, two approved blog items,
   the first raises, the second must still be called; `main()` must exit 1, not stop after the
   first). The test `test_one_failed_platform_does_not_abort_the_rest` does this; quote it.
3. Render the 2026-12-07 draft:
   `python3 tools/hermes/youtube-security-digest/blog.py ~/trendi-reports/youtube-security/2026-12-07/0CCY7ZQ7aY8/blog.md <temp-site>`
   The page must have `<ul>` / `<li>` and no `<p>- `.
4. Run `python3 tools/hermes/youtube-security-digest/check.py` (expect 23 passed).
5. Run `python3 /Users/jo/jo-jobs/youtube-security-digest/poster.py` (dry run, posts nothing).

`Status: PASS` if both defects are closed and no new publish-path defect is reproducible.
`Status: FAIL` only for a defect you can reproduce, with the command and output. Put residual
risks under "notes". Save to
`~/.workwatch/reports/hermes/chief/2026-12-09-youtube-security-digest-verify.md`.
