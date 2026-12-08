#!/usr/bin/env python3
"""Daily: find new videos from the security channels in channels.txt (free RSS, no API key),
pull transcripts with yt-dlp, and report honestly when one has no transcript.

Writes new.json (candidates incl. transcript text) and updates seen.json + pending.json.
A video is not marked seen until it has a transcript or three runs have failed.
Prints a one-line summary. Never posts.
"""
import json, os, re, subprocess, sys, tempfile, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

D = os.path.dirname(os.path.abspath(__file__))
SEEN = os.path.join(D, "seen.json")
PENDING = os.path.join(D, "pending.json")
NEW = os.path.join(D, "new.json")
MAX_ATTEMPTS = 3
WINDOW_HOURS = 36  # wider than 24 so a late or failed run does not lose a day

seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}
pending = json.load(open(PENDING)) if os.path.exists(PENDING) else {}
first_run = not seen
cutoff = datetime.now(timezone.utc) - timedelta(hours=WINDOW_HOURS)
ns = {"a": "http://www.w3.org/2005/Atom", "y": "http://www.youtube.com/xml/schemas/2015",
      "m": "http://search.yahoo.com/mrss/"}


def save_pending():
    json.dump(pending, open(PENDING, "w"), indent=1, sort_keys=True)


def parse_channels():
    """Return (handle, channel_id, scope) for every line. scope defaults to security."""
    out = []
    with open(os.path.join(D, "channels.txt"), encoding="utf-8") as fh:
        lines = fh.readlines()
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            print(f"WARN bad channels.txt line: {line!r}", file=sys.stderr)
            continue
        scope = parts[2] if len(parts) > 2 else "security"
        out.append((parts[0], parts[1], scope))
    return out


def get_transcript(url):
    return _try(url, "en-orig") or _try(url, "en")


def _try(url, langs):
    """yt-dlp subs with 3 tries + backoff; returns text ('' on failure)."""
    err = ""
    for attempt in range(3):
        with tempfile.TemporaryDirectory() as t:
            try:
                r = subprocess.run(
                    ["yt-dlp", "--no-update", "--skip-download", "--write-auto-subs",
                     "--write-subs", "--sub-langs", langs, "--sub-format", "vtt",
                     "--sleep-requests", "1", "-o", os.path.join(t, "s"), url],
                    capture_output=True, text=True, timeout=90)
                err = ((r.stderr or "").strip().splitlines() or [""])[-1]
            except subprocess.TimeoutExpired:
                err = "timeout"
            for f in sorted(os.listdir(t)):
                if f.endswith(".vtt"):
                    lines = [l for l in open(os.path.join(t, f), errors="ignore").read().splitlines()
                             if l and "-->" not in l and not l.startswith(("WEBVTT", "Kind:", "Language:"))]
                    out = []
                    for l in (re.sub(r"<[^>]+>", "", l).strip() for l in lines):
                        if l and (not out or out[-1] != l):
                            out.append(l)
                    if out:
                        return " ".join(out)[:40000]
        if "429" in err:
            import time
            time.sleep(30 * (attempt + 1))
        else:
            break
    print(f"WARN {url} [{langs}]: {err}", file=sys.stderr)
    return ""


def discover():
    """New candidates plus pending no-transcript retries. Returns list."""
    found = {}
    channels = parse_channels()
    off_brief = sum(1 for _, _, scope in channels if scope == "off-brief")
    for handle, cid, scope in channels:
        if scope == "off-brief":
            continue
        try:
            root = ET.fromstring(urllib.request.urlopen(
                f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", timeout=20).read())
        except Exception as e:
            print(f"WARN feed {handle}: {e}", file=sys.stderr)
            continue
        for e in root.findall("a:entry", ns):
            vid = e.find("y:videoId", ns).text
            pub = datetime.fromisoformat(e.find("a:published", ns).text)
            if vid in seen:
                continue
            desc = e.find("m:group/m:description", ns)
            rec = {
                "channel": handle,
                "id": vid,
                "title": e.find("a:title", ns).text,
                "url": f"https://www.youtube.com/watch?v={vid}",
                "published": pub.isoformat(),
                "description": (desc.text or "")[:1500] if desc is not None else "",
                "transcript": "",
            }
            if pub < cutoff and vid not in pending:
                continue  # old and never attempted: outside the window
            found[vid] = rec
    # pending videos still inside the retry window (three days)
    retry_floor = datetime.now(timezone.utc) - timedelta(days=3)
    for vid, p in list(pending.items()):
        if vid in seen:
            pending.pop(vid, None)
            continue
        try:
            pub = datetime.fromisoformat(p["published"])
        except Exception:
            pending.pop(vid, None)
            continue
        if pub < retry_floor or p.get("attempts", 0) >= MAX_ATTEMPTS:
            seen[vid] = p["published"]
            pending.pop(vid, None)
            print(f"WARN no transcript after {MAX_ATTEMPTS} runs: {vid} {p.get('title','')[:60]}",
                  file=sys.stderr)
            continue
        found.setdefault(vid, {**p, "transcript": ""})
    return list(found.values()), off_brief


def main():
    if "--retry-empty" in sys.argv:
        new = json.load(open(NEW))
        todo = [v for v in new if not v.get("transcript")]
        off_brief = 0
        first = False
    else:
        new, off_brief = discover()
        todo = new
        first = first_run

    for v in todo:
        v["transcript"] = get_transcript(v["url"])
        if not v["transcript"]:
            prev = pending.get(v["id"], {})
            pending[v["id"]] = {**{k: v[k] for k in ("channel", "title", "url", "published", "description")},
                                "attempts": prev.get("attempts", 0) + 1}
        else:
            seen[v["id"]] = v["published"]
            pending.pop(v["id"], None)
        json.dump(new, open(NEW, "w"), indent=1)  # checkpoint
        save_pending()
        import time
        time.sleep(6)

    json.dump(new, open(NEW, "w"), indent=1)
    if "--retry-empty" not in sys.argv:
        json.dump(seen, open(SEEN, "w"))
        save_pending()
    with_t = sum(1 for v in new if v.get("transcript"))
    print(f"new_videos={len(new)} with_transcript={with_t} pending_no_transcript={len(pending)} "
          f"off_brief_channels={off_brief} first_run={first}")


if __name__ == "__main__":
    main()
