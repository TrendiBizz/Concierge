# youtube-security-digest

Source of truth for the Hermes job `youtube-security-digest` (Trendi Desk, 08:30 NZDT).
The method is `docs/YOUTUBE_SECURITY_DIGEST.md`; this folder is the code that runs it.

| File | Job |
|---|---|
| `prompt.md` | run procedure the cron job reads |
| `channels.txt` | subscribed channels, with `security` / `off-brief` scope |
| `fetch.py` | RSS discovery, transcript retry, honest no-transcript handling |
| `draftmeta.py` | shared draft metadata parser (explicit block or H1/date fallback) |
| `blog.py` | blog draft -> site HTML + sitemap entry |
| `feeds.py` | news index card + RSS item + sitemap, idempotent |
| `poster.py` | approved-only publisher, dry-run by default, receipts |
| `card.py` | local 1080x1350 image for Instagram |
| `check.py` | preflight: source list, prompt clauses, run evidence, destinations |
| `test_tools.py` | unit tests for the feed path, channel scope and approval guard |

Install to the live job: `./install.sh`. It backs up the live files first.
`check.py` is repo-only; it reads the live job and reports.

## Test

```sh
cd tools/hermes/youtube-security-digest
python3 test_tools.py
python3 check.py --job-dir .          # against the repo copy
python3 check.py                      # against the live job
```

Runtime state (`seen.json`, `pending.json`, `new.json`, `posted.json`) belongs to the live
job, not this folder.
