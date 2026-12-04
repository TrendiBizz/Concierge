# Form builder (GHL gap item 7), 2026-12-04

**Gap:** owner could not define a lead-capture form; only the fixed site enquiry endpoint existed.
**Built:** `api/app/form_builder.py` (not `forms.py`: that file already exists for urlencoded parsing; I overwrote it
once by mistake and restored it from git before commit). Table `forms`. Owner CRUD `/owner/forms` (editor+).
Public: `GET /api/v1/forms/{id}`, `POST /api/v1/forms/{id}/submit`, `GET /api/v1/forms/{id}/embed.js` (CORS `*`).
Submission goes through `enquiries.capture` (channel `form`): lead, scoring, owner alert, workflows, timeline.
**Spam safety:** hidden honeypot `company_website` (bot gets fake success, nothing stored), 5/min per IP, 60/h per form,
strict validation (required, email, phone, select choices), off switch returns 404. Embed is built with DOM `textContent` (no HTML injection).
**Routing:** `/api/v1/forms/*` added to `@chat` in `scripts/vps/Caddyfile` (host chat.trendibizz.com); needs `sync-tooling.sh`.
**Portal:** Forms tab (`web/portal/src/Forms.tsx`), embed line to copy.
**Proof:** `api/tests/test_form_builder.py` (validation, lead created, consent, honeypot, rate limit, off switch, tenant isolation, viewer 403).
Mutation check: honeypot check disabled -> test failed (`assert 2 == 1`), restored.
**Limits:** no conditional logic, no file upload, no multi-page surveys/quizzes; plain unstyled form (inherits site CSS).
