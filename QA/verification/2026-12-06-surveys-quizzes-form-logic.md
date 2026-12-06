# 2026-12-06 Surveys, quizzes and conditional form logic

## Missing
Form builder had plain fields only; no show/hide logic, no survey or quiz, no results view.

## Fix (`api/app/form_builder.py`, `Forms.tsx`, embed script)
- `kind`: form | survey | quiz (+ `pass_mark`, `show_results`). New field type `rating` (1-5).
- Conditional logic: `show_if {key, op: eq|neq|contains|filled, value}` on a field; must reference an EARLIER field (no loops; checked on save). Evaluated on the SERVER at submit: a hidden field is not required and its answer is discarded; an answer to a hidden field never counts as a condition. The embed script hides/shows live and sends only visible answers.
- Branching = chains of show-if (a field shown by an earlier answer can itself drive later ones).
- Quiz scoring: `correct` answers + `points` per question (select, checkbox "yes", rating); score and pass/fail returned to the taker only if `show_results`. Right answers and points are NEVER sent to the public form definition.
- Surveys/quizzes may be anonymous (no email/phone needed); an anonymous response is stored but is not an enquiry; with contact details it also becomes a normal enquiry. Responses in `form_responses`.
- `GET /owner/forms/{id}/results`: response count, average score, pass rate, per-question counts / rating averages / latest text answers. Tenant scoped.
- Studio form builder: kind, show-if ("Question label = answer"), right answers, points, Results panel.

## Proof
`api/tests/test_form_logic_quiz.py` (2 tests) + existing form tests green: show-if must name an earlier field and a valid op (400); hidden required field not enforced, hidden answers not stored; Quote vs Complaint paths; public form JSON has no `correct`/`points`; quiz 3/3 pass, 1/3 fail, not-a-choice 422; rating 1-5 enforced; anonymous survey makes no lead, quiz with email does; results averages/counts/pass rate exact; other business gets 404; embed script has the logic and passes `node --check`.
Mutation: disabling server-side `show_if` evaluation fails the test (confirmed, restored).

## NOT verified
The embed script was syntax-checked and its logic read, but NOT driven in a real browser. Studio builder takes show-if as typed text (no dropdown UI). Results are tables of numbers, no charts. No per-respondent drill-down or CSV export.
