# 2026-12-02 mobile: CLS and tap targets
Cause: heading fonts gambetta-700 and switzer-600 not preloaded, font-display:swap reflowed .page-intro (CLS 0.26-0.29 on pricing, contact, concierge).
Fix: preload both on 50 pages; <=719px rule in website/site-v3.css gives footer, mailto, text-CTA and .reading-rail links a 44px min height.
Proof: Lighthouse mobile CLS 0.257/0.286 -> 0 (perf 99); Chrome 320/390/412 and WebKit 320/390 on 59 pages: 0 overflow, 0 JS errors, 0 broken images; pytest 2036 passed; seo-gate PASS.
Not covered: real iOS Simulator (no Xcode), widget form fields <16px (iOS focus zoom) untraced, inline sentence links and checkboxes left under 44px by design.
