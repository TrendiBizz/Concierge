# deploy_known_good — the Cloudflare-era worker, now versioned

`_worker.js` is the Cloudflare Pages worker that `scripts/vps/website.mjs` imports at start-up. On the
VPS it lives at `/opt/trendi/releases/<release>/website/deploy_known_good/_worker.js`, one level above
the synced site tree, so `deploy-site.sh` ships it as a separate step and verifies its sha256.

Why it is here: until 2026-12-07 the file existed only on the box. Production was running routing and
410-Gone logic (`GONE_RE`, the WordPress/WooCommerce patterns, `/sitemap_index.xml`) that no commit
described, and a hand edit to it would never have appeared in the deploy manifest. The copy committed
here is byte-for-byte what was live on 2026-12-07 (sha256 `53ac0496…b3597`).

Rules: change this file in the repo, never on the box. `deploy-site.sh` fails the deploy if the box
copy drifts from the committed bytes.
