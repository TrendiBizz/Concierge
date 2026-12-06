# 2026-12-06 Configurable dashboard widgets + custom range with comparison

## Missing
Dashboard was fixed: 12 tiles, 5 charts, 7/30/90 days, trend only against the period before.

## Fix
- `dashboard.build(start, end, compare)`: every windowed query now has an upper bound; response adds `range`, `current`, `previous` (headline figures for enquiries, won, lost, conversion, calls answered, appointments completed, invoiced, paid). `compare=previous` (equal period before) or `year` (same dates a year ago). "Last N days" still counts future bookings (regression found by `test_demo_data` and fixed).
- `GET /owner/dashboard?date_from=&date_to=&compare=` (end day included; end after start; at most 1 year; bad input 422).
- Layout per business: table `dashboard_layouts`; `GET/PUT/DELETE /owner/dashboard/layout`; 17 widgets (12 tiles, 5 charts); unknown ids 422, duplicates collapse (first wins), unmentioned widgets stay visible, at least one must show; editor role to change, anyone to read.
- Studio `Dashboard.tsx`: Customise panel (tick to hide, up/down to order, reset), From/To date pickers, compare selector, one-line comparison summary.

## Proof
`api/tests/test_dashboard_widgets.py` (2 tests): windows exact (3 now / 1 before / 2 a year ago), invalid ranges 422, layout order/hide persisted, tenant isolation, viewer 403, reset. `test_demo_data` still green.
Mutation: making `compare=year` use the previous-period window fails the range test (confirmed, restored). Studio builds.

## NOT verified
Browser click path (drag-free: up/down buttons) not driven in a real browser in this item; see final report. Attribution and ad widgets not built (no ads data). Comparison summary is text, not charts.
