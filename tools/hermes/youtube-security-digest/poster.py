#!/usr/bin/env python3
"""Approved-only poster. DRY-RUN by default: prints what WOULD post, sends nothing.

Approve: add entries to ~/trendi-reports/youtube-security/YYYY-MM-DD/approved.json:
  [{"id": "<videoId>", "platforms": ["linkedin","facebook","instagram","blog"],
    "approved_by": "Jo", "approved_at": "YYYY-MM-DDTHH:MM:SS+13:00"}]
Unapproved drafts never go out. The ledger stops double-posting. --live is blocked for a
platform whose adapter or credential is missing, and it never falls back to a personal
LinkedIn account.
"""
import glob
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = os.path.expanduser("~/trendi-reports/youtube-security")
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
LEDGER = os.path.join(HERE, "posted.json")
SITE = Path(os.path.expanduser(
    os.environ.get("TRENDI_SITE_DIR", "~/work-staging/concierge-integration/website")))
if not (SITE / "news").exists() and (SITE / "website" / "news").exists():
    SITE = SITE / "website"
REPO = SITE.parent
PLAT = {"linkedin": "linkedin.md", "facebook": "facebook.md", "instagram": "instagram.md", "blog": "blog.md"}
ENV = {"linkedin": "TRENDI_LINKEDIN_TOKEN", "facebook": "TRENDI_FB_PAGE_TOKEN",
       "instagram": "TRENDI_IG_ID", "blog": None}
BLOCKED = {}  # LinkedIn is allowed when the token is the Trendi Limited organisation token.
live = "--live" in sys.argv
ONLY = sys.argv[sys.argv.index("--platform") + 1] if "--platform" in sys.argv else ""
if os.path.exists(LEDGER):
    with open(LEDGER, encoding="utf-8") as fh:
        ledger = json.load(fh)
else:
    ledger = {}


def _clean_publish_text(s):
    """Remove internal markers that are never meant for the public: the 'Drafts only. Nothing
    published/posted.' footer and the 'IMAGE TEXT:' production label."""
    s = re.sub(r"^IMAGE TEXT:\s*", "", s.lstrip(), count=1)
    lines = [ln for ln in s.splitlines()
             if not re.match(r"^\s*(Drafts only\b|Nothing (published|posted)\.?\s*$)", ln, re.I)]
    return "\n".join(lines).strip() + "\n"


def body(path):
    """Return only the publishable prose. Draft frontmatter never goes public."""
    t = Path(path).read_text(encoding="utf-8")
    if not t.lstrip().startswith("Status: DRAFT"):
        return None
    t = re.sub(r"\A\s*Status:[^\n]*\n", "", t)
    head, sep, rest = t.partition("\n\n")
    if sep and head.strip() and all(
            re.match(r"^[A-Za-z][A-Za-z ]*:\s", line) for line in head.splitlines() if line.strip()):
        return _clean_publish_text(rest.lstrip("\n"))
    return _clean_publish_text(t.lstrip("\n"))


def load_env():
    p = os.path.expanduser("~/.hermes/profiles/trendi-desk/.env")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                k, sep, v = line.strip().partition("=")
                if sep and k and not k.startswith("#"):
                    os.environ.setdefault(k, v.strip().strip("\"'"))


def _json(url, data=None, headers=None, method=None):
    try:
        req = urllib.request.Request(url, data, headers or {}, method=method)
        return json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"api failed: HTTP {e.code} {e.read()[:300]!r}")


def publish_facebook(text, img=None):
    page = os.environ.get("TRENDI_FB_PAGE_ID", "270235042840463")
    tok = os.environ["TRENDI_FB_PAGE_TOKEN"]
    if img and os.path.exists(img):
        import uuid
        b = uuid.uuid4().hex
        def part(n, v):
            return f'--{b}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode()
        payload = (part("published", "true") + part("message", text.strip())
                   + part("access_token", tok)
                   + (f'--{b}\r\nContent-Disposition: form-data; name="source"; filename="image.png"\r\n'
                      'Content-Type: image/png\r\n\r\n').encode() + open(img, "rb").read()
                   + f"\r\n--{b}--\r\n".encode())
        r = _json(f"https://graph.facebook.com/v21.0/{page}/photos", payload,
                  {"Content-Type": "multipart/form-data; boundary=" + b}, method="POST")
        return r["id"]
    data = urllib.parse.urlencode({"message": text.strip(), "access_token": tok}).encode()
    r = _json(f"https://graph.facebook.com/v21.0/{page}/feed", data, method="POST")
    return r["id"]


def _escape_linkedin_little(text):
    """Escape reserved chars for LinkedIn /rest/posts little-text format so '(' etc. never truncate."""
    return re.sub(r"([\\|{}\[\]()<>#*_~@])", r"\\\1", text)


def publish_linkedin(text):
    import time
    exp = int(os.environ.get("TRENDI_LINKEDIN_EXPIRES_AT", "0"))
    urn = os.environ.get("TRENDI_LINKEDIN_URN", "")
    if not urn.startswith("urn:li:organization:"):
        raise SystemExit("LinkedIn token is not a company-page token. Nothing sent.")
    if exp and exp < time.time():
        raise SystemExit("LinkedIn token expired: re-run consent. Nothing sent.")
    payload = {"author": urn, "commentary": _escape_linkedin_little(text.strip()), "visibility": "PUBLIC",
               "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [],
                                "thirdPartyDistributionChannels": []},
               "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}
    req = urllib.request.Request("https://api.linkedin.com/rest/posts", json.dumps(payload).encode(), {
        "Authorization": "Bearer " + os.environ["TRENDI_LINKEDIN_TOKEN"],
        "Content-Type": "application/json", "X-Restli-Protocol-Version": "2.0.0",
        "LinkedIn-Version": "202611"})
    try:
        r = urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"linkedin post failed: HTTP {e.code} {e.read()[:300]!r}")
    post_id = r.headers.get("x-restli-id", "?")
    verify_linkedin(post_id, text.strip())
    return post_id


def verify_linkedin(post_id, expected_text):
    """Read back a published LinkedIn post and fail if it was silently truncated."""
    url = "https://api.linkedin.com/rest/posts/" + urllib.parse.quote(post_id, safe="")
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + os.environ["TRENDI_LINKEDIN_TOKEN"],
        "X-Restli-Protocol-Version": "2.0.0",
        "LinkedIn-Version": "202611",
    })
    data = json.load(urllib.request.urlopen(req, timeout=30))
    live_text = (data.get("commentary") or "").strip()
    min_len = int(len(expected_text) * 0.8)
    if len(live_text) < min_len:
        raise SystemExit(
            f"linkedin read-back TRUNCATED ({post_id}): sent {len(expected_text)} chars, "
            f"live has {len(live_text)} chars"
        )
    return len(live_text)


def publish_instagram(text, img):
    import time
    import uuid
    tok = os.environ["TRENDI_FB_PAGE_TOKEN"]
    page = os.environ.get("TRENDI_FB_PAGE_ID", "270235042840463")
    ig = os.environ["TRENDI_IG_ID"]
    b = uuid.uuid4().hex

    def part(n, v):
        return f'--{b}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode()

    payload = (part("published", "false") + part("access_token", tok)
               + (f'--{b}\r\nContent-Disposition: form-data; name="source"; filename="i.png"\r\n'
                  'Content-Type: image/png\r\n\r\n').encode() + open(img, "rb").read()
               + f"\r\n--{b}--\r\n".encode())
    pid = _json(f"https://graph.facebook.com/v21.0/{page}/photos", payload,
                {"Content-Type": "multipart/form-data; boundary=" + b}, method="POST")["id"]
    url = _json(f"https://graph.facebook.com/v21.0/{pid}?fields=images&access_token={tok}")["images"][0]["source"]
    c = _json(f"https://graph.facebook.com/v21.0/{ig}/media",
              urllib.parse.urlencode({"image_url": url, "caption": text.strip(),
                                      "access_token": tok}).encode(), method="POST")["id"]
    for _ in range(10):
        if _json(f"https://graph.facebook.com/v21.0/{c}?fields=status_code&access_token={tok}").get("status_code") == "FINISHED":
            break
        time.sleep(3)
    return _json(f"https://graph.facebook.com/v21.0/{ig}/media_publish",
                 urllib.parse.urlencode({"creation_id": c, "access_token": tok}).encode(), method="POST")["id"]


def make_ig_image(draft_dir):
    out = os.path.join(draft_dir, "image.png")
    if os.path.exists(out):
        return out
    head = Path(draft_dir, "blog.md").read_text(encoding="utf-8").split("\n\n", 1)[0]
    meta = {k.strip().lower(): v.strip() for k, _, v in (l.partition(":") for l in head.splitlines())}
    title = meta.get("title") or "Security update"
    sub = meta.get("lede") or "What it means for your business."
    subprocess.run([sys.executable, os.path.join(HERE, "card.py"), out, title[:90], sub[:140]],
                   check=True)
    return out


def publish_blog(draft_dir, draft):
    subprocess.run([sys.executable, os.path.join(HERE, "blog.py"), draft, str(SITE)], check=True)
    subprocess.run([sys.executable, os.path.join(HERE, "feeds.py"), draft, str(SITE)], check=True)
    subprocess.run(["python3", "scripts/seo/build_search_index.py"], cwd=REPO, check=True)
    for check in (["python3", "scripts/seo/site_seo.py", "check"],
                  ["python3", "scripts/seo/link_audit.py"]):
        r = subprocess.run(check, cwd=REPO, capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit(f"site check failed: {' '.join(check)}\n{r.stdout[-1500:]}{r.stderr[-800:]}")
    from draftmeta import read as read_draft
    slug = read_draft(draft)[0]["slug"]
    return f"https://trendibizz.com/news/{slug}"


def publish(plat, text, item, day):
    if plat == "blog":
        return publish_blog(os.path.join(day, item["id"]), os.path.join(day, item["id"], "blog.md"))
    if plat == "facebook":
        if not os.environ.get("TRENDI_FB_PAGE_TOKEN"):
            raise SystemExit("TRENDI_FB_PAGE_TOKEN not set. Nothing sent.")
        img = os.path.join(day, item["id"], "image.png")
        return publish_facebook(text, img if os.path.exists(img) else None)
    if plat == "instagram":
        if not (os.environ.get("TRENDI_FB_PAGE_TOKEN") and os.environ.get("TRENDI_IG_ID")):
            raise SystemExit("TRENDI_FB_PAGE_TOKEN/TRENDI_IG_ID not set. Nothing sent.")
        img = make_ig_image(os.path.join(day, item["id"]))
        return publish_instagram(text, img)
    if plat == "linkedin":
        if not (os.environ.get("TRENDI_LINKEDIN_TOKEN") and os.environ.get("TRENDI_LINKEDIN_URN")):
            raise SystemExit("LinkedIn token/URN not set. Nothing sent.")
        return publish_linkedin(text)
    raise SystemExit(f"no adapter for {plat}. Nothing sent.")


BANNED_COPY = re.compile(r"small[\s\-]*business|smallbusiness", re.I)


def copy_rule_hits(text):
    return [m.group(0) for m in BANNED_COPY.finditer(text or "")]


def main():
  load_env()
  n = 0
  failures = []
  for approved_path in sorted(glob.glob(f"{ROOT}/*/approved.json") + glob.glob(f"{ROOT}/*/auto-approved.json")):
      day = os.path.dirname(approved_path)
      with open(approved_path, encoding="utf-8") as fh:
          approved_items = json.load(fh)
      for item in approved_items:
          if str(item.get("approved_by", "")).strip().lower() != "jo" or not item.get("approved_at"):
              print(f"SKIP {item.get('id')}: approval lacks approved_by=Jo and approved_at")
              continue
          for plat in item.get("platforms", []):
              if ONLY and plat != ONLY:
                  continue
              key = f"{item['id']}:{plat}"
              if plat not in PLAT:
                  print(f"SKIP {key}: unknown platform")
                  continue
              if plat in BLOCKED:
                  print(f"SKIP {key}: {plat} blocked ({BLOCKED[plat]})")
                  continue
              if key in ledger:
                  print(f"SKIP {key}: already posted")
                  continue
              draft_dir = os.path.join(day, item["id"])
              draft = os.path.join(draft_dir, PLAT[plat])
              text = body(draft) if os.path.exists(draft) else None
              if text is None:
                  print(f"SKIP {key}: draft missing or not a draft file ({draft})")
                  continue
              if ENV[plat] and not os.environ.get(ENV[plat]):
                  print(f"SKIP {key}: {ENV[plat]} not set")
                  continue
              hits = copy_rule_hits(text)
              if hits:
                  print(f"SKIP {key}: copy rule breach — {sorted(set(hits))} in {draft}. Nothing sent.")
                  failures.append(key)
                  continue
              print(f"{'POST' if live else 'DRY-RUN would post'} {key}: "
                    f"{len(text.split())} words | {text.strip()[:90]!r}")
              if live:
                  try:
                      receipt = publish(plat, text, item, day)
                  except (SystemExit, Exception) as e:
                      print(f"  FAILED {key}: {e}")
                      failures.append(key)
                      continue
                  ledger[key] = {"status": "posted", "receipt": receipt,
                                 "at": datetime.now(timezone.utc).isoformat()}
                  with open(LEDGER, "w", encoding="utf-8") as fh:
                      json.dump(ledger, fh, indent=1)
                  print(f"  receipt: {receipt}")
              n += 1
  print(f"approved items processed: {n} (live={live})")
  if failures:
      print(f"failed platforms: {len(failures)}: {', '.join(failures)}")
      raise SystemExit(1)


if __name__ == "__main__":
    main()
