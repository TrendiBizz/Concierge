# GoHighLevel gap audit (2026-12-04)

Source: gohighlevel.com home + help.gohighlevel.com category indexes, read 2026-12-04 by a fetch agent.
Product pages per feature were NOT readable (URLs not exposed); items marked UNK were not confirmed on GHL's side.
Our column = grep of api/app + web/portal/src (presence of code, not quality).

| Area | GHL has | We have | Gap | Size |
|---|---|---|---|---|
| Contacts | Smart Lists, bulk tag add/remove, CSV import, custom fields, contact types, followers, associations | CSV import/export (portability.py), bulk-assign, assignee, companies | No saved filters/smart lists, no tags, no custom fields, no followers | M-L |
| Conversations | Unified SMS/Messenger/IG/WhatsApp/livechat, filters, mark read, Conversation AI, starred | Inbox (Texts), Meta + WhatsApp inbound, chat, voice AI | No starred, no filters by channel/assignee/tag, no SLA sort | M |
| Pipelines | Opportunities, bulk actions, CSV import, followers, stage automation | Pipeline board, stages | No bulk actions, no opportunity import, stage-change automation UNK | M |
| Calendars | Services, rentals, groups, field services, paid calendars, round-robin UNK, 2-way sync | Booking links, calendar connection, ics feed, reminders | No paid calendars, no calendar groups/round-robin, no rentals | M |
| Workflows | Visual builder, 29 triggers, 34 actions, AI assistant | Fixed automation (alerts, reminders, review request, webhooks) | No owner-configurable workflows | L |
| Email marketing | Campaigns, templates, brand boards, stats, dedicated domain, A/B UNK | Reactivation campaigns (consent-gated), email templates, email_domain | No newsletter builder, no per-campaign open/click stats UI | M |
| SMS | Campaigns, snippets, A2P registration, templates | Campaigns (consent-gated), saved replies, device SMS | A2P registration flow not in product | M |
| Social planner | 53 articles: tag/mention, location, Pinterest, Content AI; CSV bulk, categories, recurring UNK | 7 networks, approval gate, dry-run, now with pause/cap/missed-window guards | No recurring posts, no CSV bulk, no AI caption helper in composer (verify), no Pinterest | M |
| Reputation | Review requests (26 articles), AI review reply, widgets, video testimonials, competitor analysis, GBP | Review request automation, gbp_reviews, CSAT, dashboard widgets | No review-reply AI, no website review widget, no video testimonials | M |
| Forms/surveys | Forms, surveys, quizzes, conditional logic UNK | CSAT only; site enquiry endpoint | No form builder, no surveys/quizzes | L |
| Websites/funnels | Funnels, sites, blog, chat widget, QR, webinars | Site tools, chat widget, QR code | No funnel/page builder (out of scope for a receptionist product) | skip |
| Memberships/courses | Courses, communities, certificates | none | Out of scope | skip |
| Payments | Invoices+estimates, payment links, text-2-pay, tap-2-pay, subscriptions, gift cards, coupons, recurring invoices UNK | Quotes, invoices, payment link, products | No recurring invoices, coupons, gift cards, subscriptions for the owner's customers | M |
| Documents | Contracts, e-signature UNK | Quote acceptance | No standalone e-sign contracts | L |
| Phone | Call tracking, number pool, voicemail drop, ringless VM, call scripts, number intelligence, Voice AI, missed-call text-back | Telephony, call forwarding, call insights, missed-call recovery, voicemail, voice AI | No call tracking number pool / source attribution, no voicemail drops | M |
| Reporting | Dashboard widgets (33), attribution, custom reports, marketing audit | Dashboard (12 tiles, 5 charts, trend), reports, CSV export | No configurable widgets, custom date comparison, attribution, ads widgets (no ads data) | M |
| Mobile/white-label | Mobile app, white-label, snapshots, SaaS mode | PWA install, tenant brand | No snapshots/templates for new businesses (onboarding covers part) | M |
| Onboarding / empty states | Snapshots ship structure only (no contacts) | Sample data panel on first-run (2026-12-04), dashboard banner + clear | done | done |
| Lead scoring | yes | scoring.py (present) | verify surfaced in UI | S |
| Referral/affiliate | Affiliate manager, loyalty | referral code in schema only | no owner-facing program | M |

## Suggested build order (value for a small-business receptionist product)
1. Saved views + tags + bulk tag on Contacts (smart-list core) - M
2. Conversation filters (channel/assignee/starred) - M
3. Recurring invoices - M (coupons dropped, Jo 2026-12-05: not needed)
4. Review-request/reply AI + website review widget - M
5. Social recurring posts (after Social is enabled for customers) - M
Skip: funnels, courses, communities (not our product).

## Addendum: "agency operating system" review (Jo's pasted analysis, 2026-12-04)
GHL is an agency OS (sub-accounts, white-label resale, funnels, e-commerce). Concierge is a per-business receptionist/CRM. Missing vs that list:
| GHL claim | Ours | Verdict |
|---|---|---|
| Multi-client sub-accounts + agency dashboard | one tenant per business, admin tooling only | build only if reselling to agencies (L) |
| White-label resale under own brand | tenant brand colours/name only | partial; reseller mode = L |
| Lead distribution (round-robin) | manual assign + bulk-assign | gap, S-M: auto-assign on new enquiry |
| Funnels / website / store builder | none | out of scope |
| E-commerce triggers (product view, add-to-cart, abandoned cart), Shopify LTV sync | none | out of scope unless a store customer asks |
| Order forms with upsell/signature/file upload | quotes + invoices only | partial |
| WhatsApp Business API | present (meta_inbound) | have |
| Workflow builder, any trigger -> multi-channel | fixed automations only | biggest real gap (L) |
| AI cost transparency (GHL's weak point: surprise bills, refund disputes) | AI included in plan | advantage: keep flat pricing, show usage in Billing |
| Support quality (GHL 3.6/5, slow humans) | n/a | advantage: keep human-reachable support as a selling point |
| Learning curve / complex setup | guided onboarding + sample data | advantage: keep it simple |
## Build status (2026-12-04)
Items 1-10 of Jo's order are built, tested (mutation-checked) and have QA notes in `QA/verification/2026-12-04-*.md`:
1 contacts tags/bulk tags/saved views. 2 inbox search/starred/needs-reply. 3 recurring invoices (coupons NOT built).
4 reviews: AI reply drafts + website widget. 5 social recurring posts (drafts only). 6 workflows v1 (lead/appointment triggers, sms/email/task/alert steps).
7 form builder (public embed, honeypot + rate limit). 8 call tracking (attribution on numbers already owned; buying numbers/number pool NOT built, needs Jo's yes).
9 custom fields on contacts (typed, filter, contact view). 10 round-robin lead assignment.
Still not built: gift cards, e-sign contracts, surveys/quizzes, conditional form logic, voicemail drop, A2P registration flow, configurable dashboard widgets, snapshots, agency/sub-account mode.

## What we still need to learn about GHL (UNK items above)
Product pages were not readable, so UNK rows are unconfirmed. Any one of these closes them: (a) a GHL trial or a sub-account login (read-only is enough),
(b) screen recordings of the Workflows builder, Calendars (round-robin, paid), Forms/Surveys, Email builder and Phone/Call tracking, (c) help-centre article URLs per feature
(help.gohighlevel.com/support/solutions/articles/...), (d) the pricing page and plan comparison (what is gated to which plan).

## GHL research round 2 (2026-12-04, web search + GHL help centre)
Sources: help.gohighlevel.com Sub-Account Launchpad (modified 2026-09-11) and Agency Launchpad; G2 / review-site summaries (third-party, directional only).
- **How GHL onboards:** "LaunchPad" checklist in the left menu. Five areas (Foundational Setup, Marketing and Lead Generation, Sales and Conversations, Website and Monetization, E-commerce), each action has a short video (picture-in-picture) and a click-by-click Product Tour Guide that validates each step and marks it done. Progress bar, role-based visibility, per-plan switch, in-app nudges, banners, announcements builder, 13 locales. Only on newer accounts (A/B test).
- **No help widget, tooltips, search or AI help** found in GHL's own LaunchPad pages. Support is the human team; G2 lists support as both most-cited strength (135) and weakness (billing and cancellation slow).
- **GHL's own weak points (G2, ~650 reviews):** learning curve (140 mentions), missing features (91), clunky CRM, slow setup of basic things, bloat and UI lag, paying for features never used, billing/cancellation support. Plans $97 / $297 / $497 per month; reselling (SaaS mode), rebilling and some API only on top plan; SMS/phone usage extra.
- **What we still lack vs GHL (not out of scope):** snapshots/templates for new businesses, announcements/nudges channel, per-action tour videos, A2P flow, e-sign, surveys/quizzes, configurable dashboard widgets, white-label/agency mode.
- **Where we are ahead:** guided Setup assistant, flat pricing with AI included, simpler menu, consent-gated sends, real-state "Getting started" list (built 2026-12-04: Help centre).


## Update 2026-12-05 (all deployed, verify-deploy exit 0)
Built: workflows v2 (8 triggers, add_tag/voicemail_drop/whatsapp actions, AI draft), e-sign contracts, voicemail drops (OFF until VOICEMAIL_DROPS_ENABLED), A2P registration helper (no submission), AI review replies (draft / auto-approve safe 4-5 star), recurring invoice auto-email + gift cards, newsletter builder with click/open stats, WhatsApp opt-in template sends, add-ons catalogue (ADDONS_ENFORCED off), onboarding "more you can switch on". Coupons dropped by Jo. QA notes: QA/verification/2026-12-05-*.md.
Still not built: dedicated email IP, HIPAA, premium prospecting, white-label mobile app, hosting, domain purchasing (all cost money; need Jo), surveys/quizzes, conditional form logic, snapshots, agency/sub-account mode, configurable dashboard widgets.

## Update 2026-12-06 (Jo's order: build every missing CRM item; QA notes `QA/verification/2026-12-06-*.md`)
Built, tested (mutation-checked), documented; deploy status in the last line of each QA note and in HANDOFF:
1. CRM as source of truth (Phase 2): per-tenant opt-in, CRM wins on 5 fields, read-through with budget + breaker + cache fallback, DNC kept, orphan/merge. Fakes only, no live vendor call.
2. Jobs / work orders (quote accepted -> job; done -> invoice offer; photos; Studio tab).
3. Customer portal (passwordless magic link; quotes, bookings, jobs, invoices; accept/pay on existing links).
4. Accounting: Xero was export-only; now contacts in + paid status back; QuickBooks Online added (sandbox host). Fakes only.
5. Configurable dashboard widgets, custom date range, previous-period / same-dates-last-year comparison.
6. Starter packs (plumber, electrician, builder, cleaner, dentist): structure only.
7. Surveys, quizzes, conditional show-if logic, results view in the form builder.
8. Agency / sub-account mode: dashboard, switcher, white-label brand + custom-domain field (stored only), isolation tests.
9. Rough edges: real lead scores (cause: unscored rows), Contacts list first, Bookings opens on appointments, grouped sidebar.
Still not built (cost money or need Jo): dedicated email IP, HIPAA add-on, buying numbers / number pool, white-label mobile app, hosting, domain purchasing and DNS for agency custom domains, paid prospecting data. Coupons not wanted.
