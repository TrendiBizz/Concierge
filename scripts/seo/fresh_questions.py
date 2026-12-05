#!/usr/bin/env python3
"""Find fresh (past 24h) questions across ALL Trendi offerings: Jo's method, quote search
"niche" "how do I", Google tools > past 24 hours. Manual helper only.
Usage: fresh_questions.py [--open]   --open = just open the searches in your own browser."""
import sys, json, re, time, pathlib, datetime, urllib.parse
ROOT = pathlib.Path(__file__).resolve().parents[2]; OUT = ROOT / 'outputs/fresh-questions'; OUT.mkdir(parents=True, exist_ok=True)
SEEN = OUT / 'seen.json'
# offering -> (niche phrases, question openers). Phrases are quoted exactly, like in the video.
OFFER = {
 'Concierge (AI receptionist, missed calls, bookings)': (['AI receptionist', 'missed calls', 'answering service', 'after hours calls', 'virtual receptionist'],
     ['how do I', 'any advice', 'can anyone', "what's the best way to", 'has anyone tried', 'anyone use']),
 'SEO and AI visibility': (['not showing up on Google', 'show up in ChatGPT', 'AI search', 'local SEO', 'Google Business Profile'],
     ['how do I', 'any advice', 'can anyone help', 'has anyone']),
 'Pen testing and website security': (['penetration test', 'website hacked', 'security audit small business', 'pen test cost'],
     ['how do I', 'any advice', 'can anyone', 'has anyone']),
}
BAD = ('upwork.', 'fiverr.', 'yelp.', 'blink.new', 'amazon.', 'ebay.', 'pinterest.', 'tiktok.com/discover')
GOOD = ('reddit.com', 'facebook.com/groups', 'quora.com', 'linkedin.com', 'stackexchange.com', 'stackoverflow.com', 'news.ycombinator.com',
        'community.', 'forum', 'discourse', 'whirlpool.net.au', 'geekzone.co.nz', 'x.com', 'twitter.com', 'instagram.com')
def queries():
    for off, (niches, phr) in OFFER.items():
        for n in niches:
            for p in phr[:3]: yield off, f'"{n}" "{p}"'
def url(q): return 'https://www.google.com/search?q=' + urllib.parse.quote_plus(q) + '&tbs=qdr:d&hl=en&num=10'
if '--open' in sys.argv:
    import webbrowser
    for _, q in list(queries())[:8]: webbrowser.open_new_tab(url(q))
    sys.exit(0)
# Automated Google queries get this network captcha-blocked (tested 2026-12-05: ~60 queries tripped it,
# DuckDuckGo too). So the unattended run is Hermes job trendi-fresh-questions (web search tool).
# This script only opens the searches in YOUR browser for the manual run.
print('Use --open (manual). Unattended run = Hermes job trendi-fresh-questions.'); sys.exit(1)
