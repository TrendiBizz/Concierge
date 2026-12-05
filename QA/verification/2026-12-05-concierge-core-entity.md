# Concierge as the core entity (2026-12-05)
Cause: homepage gave SEO and pen testing equal-weight panels; the 4 existing alternative pages had 0 inbound links (orphans); Ruby and Dialpad comparison spokes were missing.
Fix: removed svc-seo/svc-pen panels and rewrote homepage description/schema to lead with Concierge (nav and footer still link /seo and /penetration-testing); sitewide footer "alternative" links (all pages now >=3 inbound); built /ruby-receptionists-alternative and /dialpad-ai-receptionist-alternative via scripts/seo/make_alt_pages.py (each links to "/" in the lead); tests updated (homepage no longer carries svc-pen; page counts).
Proof: seo-gate PASS, page_gate PASS both new pages, suite 2196 passed. Facts: QA/verification/2026-12-05-competitor-facts.md.
