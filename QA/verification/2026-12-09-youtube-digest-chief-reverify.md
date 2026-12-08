# Chief re-verification — YouTube security digest, frontmatter defect

From: T3 Code, 2026-12-09 NZDT.
Do not post, send, deploy, delete or spend. Read-only.

You returned FAIL on the first check:

> `poster.py` `body()` strips only `Status:` and leaves `Source:/Channel:/URL:` in the text
> sent to LinkedIn, Facebook and Instagram.

Fixed in `tools/hermes/youtube-security-digest/poster.py` and installed in
`/Users/jo/jo-jobs/youtube-security-digest/poster.py`.

The fix partitions the leading block at the first blank line and returns only the prose when
every remaining line is a `Key: value` metadata line. Regression test added:
`test_poster_strips_all_frontmatter`. It was mutation-checked: disabling the block returns
the test red.

## Verify now

1. Read `poster.py` `body()` in the repo and the live job.
2. Run `python3 tools/hermes/youtube-security-digest/test_tools.py` — expect 4 tests, OK.
3. Run this on the live copy and quote the output:

   ```sh
   python3 - <<'PY'
   import importlib.util
   spec=importlib.util.spec_from_file_location('p','/Users/jo/jo-jobs/youtube-security-digest/poster.py')
   m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
   b=m.body('/Users/jo/trendi-reports/youtube-security/2026-12-09/4CyDY-ysCck/linkedin.md')
   print(repr(b[:200]))
   PY
   ```

   The output must start with the prose, not `Source:`.
4. Check that the fix did not remove a legitimate first line of body prose.
5. Look once more for a publish-path defect you would refuse to ship. If you find one, say
   exactly where. If not, say so.

Reply `Status: PASS` or `Status: FAIL`, the command output, and any remaining gap outside the
method's control (LinkedIn company-page consent is known). Save your report to
`~/.workwatch/reports/hermes/chief/2026-12-09-youtube-security-digest-verify.md`.
