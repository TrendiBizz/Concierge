# 2026-11-29 — one price: GST wording removed, chat figure re-captured

Cause: operator decision "one price, no NZ/GST wording". GST text remained in price notes, FAQs, llms.txt, products.js, terms.html and inside the home/concierge chat screenshot (the bot reply then mentioned 15% GST).
Fix: 72daee1 (price notes/FAQs, healthcheck message + test); this commit removes the terms.html GST sentence and replaces concierge-test-conversation.webp with a fresh live capture (headless Chrome, widget on /concierge, question "How much does Concierge cost?", language picker hidden; real reply, USD $199, no GST). Captions say 29 November 2026.
Proof: live fetch of /, /pricing, /concierge, /ai-office, /ai-office-cost, /seo, /llms.txt shows GST=0, no $250; full suite 2020 passed; site_seo check + seo-gate (see commit).
