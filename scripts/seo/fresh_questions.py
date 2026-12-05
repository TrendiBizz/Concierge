#!/usr/bin/env python3
"""Open Google 'past 24 hours' quote searches for our niche in YOUR browser (Jo's method:
"niche" "how do I", tools > past 24 hours). Scripts get captchaed, a real browser does not.
Usage: fresh_questions.py [--open]   (no flag = just print the links)"""
import sys, urllib.parse, webbrowser
NICHES = ['missed calls', 'AI receptionist', 'answering service', 'after hours calls', 'receptionist small business']
PHRASES = ['how do I', 'any advice', 'can anyone help', "what's the best way to", 'has anyone tried']
links = []
for n in NICHES:
    for p in PHRASES:
        q = urllib.parse.quote_plus(f'"{n}" "{p}"')
        links.append(f'https://www.google.com/search?q={q}&tbs=qdr:d')
print('\n'.join(links))
if '--open' in sys.argv:
    for u in links[:6]: webbrowser.open_new_tab(u)
