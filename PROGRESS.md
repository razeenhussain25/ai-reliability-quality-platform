# Progress and handover (2026-12-14)

| Component | Status | Evidence | Next action |
|---|---|---|---|
| Architecture | Implemented (approved) | Phase 0 report | None |
| Shared data contracts | Executed successfully in Claude's Linux sandbox | 12 tests on Python 3.14.6 and on the user's Windows 3.14.3 | None |
| Playwright/API QA | In progress | Reference app: 20 tests, smoke, UI check in Linux sandbox | Run on Windows, then Playwright API tests |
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
- Done: reference app (FastAPI 0.165.0, uvicorn 0.55.0, pinned in requirements.txt).
- Next: Playwright API tests + reporter writing run and test_result records; then browser and security tests.
- @playwright/test 1.65.x, Chromium only at first. Playwright lists Windows 11+: winver still to be confirmed.

## Open issues
- Reference app not yet run on Windows. No CI yet.
- Registration workflow is not built.
- Rejected-login attempts count toward the same per-user limit as good ones.
