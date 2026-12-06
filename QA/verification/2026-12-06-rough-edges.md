# 2026-12-06 Rough edges seen in the demo

## 1. Lead score badge "cold 0" on every contact
Cause: leads written without going through `scoring.apply` (sample data from `demo_data.seed`, imports, older rows) keep the column defaults `score=0, score_label='cold', scored_at=NULL`; the Enquiries list printed that default as if it were a verdict. Real, scored leads were fine.
Fix: `scoring.rescore_tenant(unscored_only=True)` runs on the first listing (`GET /owner/crm`) and at the end of the sample-data seed, so every lead gets a real explained score; Studio shows the badge only when the lead has been scored and is not a reasonless "cold 0".
Proof: `api/tests/test_lead_score_visible.py` (a lead with phone, email, consent and "how much ... today ... urgently" becomes warm/hot with reasons; an empty lead is scored 0 genuinely; no `scored_at IS NULL` left); `test_demo_data` green. Mutation: removing the lazy rescoring fails the test (confirmed, restored).

## 2. Contacts opened with the custom-field builder above the list
Fix: the builder is behind a "Custom fields" button (collapsed by default; still mounted so field values keep rendering). The people list is first. File `CrmQuotes.tsx` (`Contacts`).

## 3. Bookings opened on setup steps
Fix: when booking is on and hours are saved ("configured"), the setup checklist is not shown and Appointments is moved to the top (CSS order); calendar/rules cards follow. Unconfigured tenants still get the checklist first. `App.tsx` (`Bookings`).

## 4. Sidebar with ~35 entries
Fix: groups regrouped (Customers 5, Sales 4, Marketing 4, Insights 1, Settings 5 shown by default); the rest sit behind a per-group "More (n)" toggle, and the open page's entry is always visible. Groups still fold; Cmd-K still lists every entry (`NAV` is its source). Forms entry renamed "Forms and surveys".

## NOT verified
These Studio layout changes compile (`pnpm run build`) but were not driven in a real browser in this session (see final report for what was checked after deploy). Nothing hides a feature permanently: "More" is one click, Cmd-K is unchanged.
