# Progress and handover (2026-12-15)

| Component | Status | Evidence | Next action |
|---|---|---|---|
| Architecture | Implemented (approved) | Phase 0 report | None |
| Shared data contracts | Executed successfully in Claude's Linux sandbox | 12 tests on Python 3.14.6 and on the user's Windows 3.14.3 | None |
| Playwright/API QA | In progress | API passed on Windows; 38 tests in sandbox | Browser tests on Windows; first CI run |
| RAG evaluation | Not started | | Phase 3 |
| Power BI dashboard | Not started | CSV export ready | Phase 4 |
| Integration | Not started | | Phase 5 |
| Final validation | Not started | | Phase 6 |

## Decisions
- Reference app, synthetic data only, no paid APIs, local-first.
- Added to the Phase 0 draft: `producer`, `call_index`, `score_status`, `higher_is_better`.
- Phase 1 tests use stdlib unittest. Feedback table deferred until a source exists.

## Environment (user's PC)
Node 24.13.1, npm 11.8.0 (use npm.cmd / npx.cmd), Python 3.14.3, Git 2.56.1, Power BI Desktop.

## Phase 2
- Passed on Windows 11 26H2 (build 26300.10253): reference app, 20 Python tests, smoke run, 26 API tests,
  0 rejected telemetry (@playwright/test 1.65.1).
- Added: 12 Chromium tests (UI-AUTH, UI-ASK, UI-ERR) and `.github/workflows/quality.yml`.
- In Claude's Linux sandbox (Node 22, Python 3.12, npm-packaged Chromium 158 instead of Playwright's build):
  38 passed repeatedly, 20 Python tests OK, smoke OK, 0 rejected.
- Fixed in `reference_app/static/app.js`: a reply arriving after sign-out was shown to the next user.
  UI-ERR-005 covers it (failed 5 of 5 on the old code).
- Not yet run: browser tests on Windows; the workflow on GitHub.
- Next: run both, then Phase 3 (RAG evaluation).

## Open issues
- Registration workflow is not built.
- Rate limiter is keyed by user name (made-up names get their own bucket, memory is unbounded) and counts
  successful sign-ins too. Acceptable for a localhost demo only.
- If sign-out cannot reach the server, the page clears but the server session lives until it expires (1 hour),
  and the user is not told.
- Client timeout behaviour is not tested yet.
