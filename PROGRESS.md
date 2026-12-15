# Progress and handover (2026-12-15, Phase 4)

| Component | Status | Evidence | Next action |
|---|---|---|---|
| Architecture | Implemented (approved) | Phase 0 report | None |
| Shared data contracts | Executed successfully in Claude's Linux sandbox | 12 tests on Python 3.14.6 and on the user's Windows 3.14.3 | None |
| Playwright/API QA | Complete | 38 tests on Windows; 20 Python tests; first CI run passed | None |
| RAG evaluation | Closed | Windows: 28 tests, gate passed; CI passed (793c57c) | None |
| Power BI dashboard | Pipeline tested in sandbox; M, DAX and report not run in Power BI | 36 Python tests | Follow powerbi/BUILD.md on Windows |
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
- Closed: browser tests passed on Windows (38 total, 0 rejected); `quality.yml` passed on `main`.

## Phase 3
- Added `rag_eval/`, `tests/test_rag_eval.py`, a CI step and a README section. Reference app unchanged.
- Sandbox (Python 3.12, Node 22): 28 Python tests, smoke, RAG gate and 26 API tests passed, 0 rejected.
  The 12 browser tests were not rerun (no app or UI change). No new dependencies.
- Baseline: 30 cases, 6 with failures: retrieval misses RAG-009, 010, 023; missing abstention RAG-015, 028, 030.
- For the user to judge: RAG-015 and 028 answer with an agreement that names its own company. Labelled as
  wrong (should abstain) before the run; not a data leak.
- `retrieval_hit.relevance_grade` stays null; labels live in the dataset.
- Phase 4: join `evaluations.test_case_id` to `data/rag_report/cases.csv`, filtering `test_suite = rag_golden`.
  `data/raw` request counts include evaluation and test traffic.

## Open issues
- Registration workflow is not built.
- Rate limiter is keyed by user name (made-up names get their own bucket, memory is unbounded) and counts
  successful sign-ins too. Acceptable for a localhost demo only.
- If sign-out cannot reach the server, the page clears but the server session lives until it expires (1 hour),
  and the user is not told.
- Client timeout behaviour is not tested yet.
- Retrieval has no synonym or typo handling, and abstention uses term overlap only (see Phase 3 failures).

## Phase 4
- Added `observability/curate.py` (star schema to `data/curated`), `powerbi/` (M, DAX, build guide),
  `tests/test_curate.py`, a CI step. `rag_eval` runs now record environment (ci/local) and commit.
- Sandbox (Python 3.12, Node 22): 36 Python tests, smoke, RAG gate, type check, 26 API tests, 0 rejected;
  curated RAG scores match `data/rag_report/report.json`. The 12 browser tests did not run here
  (no browser installed; no app or UI change).
- Measured data has no tokens or cost (local extractive model). `--include-samples` adds synthetic ones.
- Next: on Windows run the pipeline, build the report, compare with `expected_kpis`, push and check CI.

## Phase 5
- Added `observability/release_gate.py` (pure QA summary + verdict + report), `observability/run_pipeline.py`
  (`python -m observability.run_pipeline`), `tests/test_release_gate.py`, `tests/test_run_pipeline.py`;
  `quality.yml` now runs the pipeline as one step (job timeout 20 min) and publishes the gate report; README updated.
- Decisions (approved): flaky tests warn and are reported; RAG gate unchanged (critical = 1.0 plus no regression vs
  baseline, no average thresholds); no skip options. Exit 0 pass, 1 rule failed, 2 evidence not trustworthy.
- Sandbox (Python 3.12, Node 22): 73 Python tests OK (37 new), smoke OK, type check OK. Real run with the API project
  only: 26 tests passed, RAG gate pass, 0 rejected, curation matched, exit 2 because Chromium is not installed here
  (as designed). **Not run here: the 12 Chromium tests and the full pipeline with both projects, nor the CI run.**
- Next, on Windows: run the pipeline (expect exit 0, 38 tests, 30 RAG cases with 6 baselined failures), push, check CI.
  Remove the duplicate root `PowerBI-BUILD.md` if tracked (`git ls-files PowerBI-BUILD.md`, then `git rm`).
- Open: QA timeout kills `npm` only; port can be taken between choosing and use; cloud/delivery is Phase 6.

