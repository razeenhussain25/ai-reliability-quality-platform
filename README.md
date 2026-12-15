# AI Reliability & Quality Engineering Platform

Phase 1: data contracts. Phase 2: reference app, API and browser tests, CI. Phase 3: RAG evaluation. Phase 4: Power BI. Phase 5: one-command pipeline and release gate. **All knowledge base and sample data is synthetic.**

## Setup (Windows PowerShell, in this folder; no execution-policy change)

    python --version        # expect 3.14.x
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt

The venv is not activated, so no `.ps1` script runs. Node.js is needed only for the Playwright tests.

## Validate Phase 1

    .\.venv\Scripts\python.exe -m unittest -v
    .\.venv\Scripts\python.exe -m observability.validate contracts\samples\valid data\curated
    $LASTEXITCODE
    .\.venv\Scripts\python.exe -m observability.validate contracts\samples\invalid data\rejected_demo
    $LASTEXITCODE
    Get-Content data\rejected_demo\rejected.jsonl

Expected:

| Command | Result |
|---|---|
| unittest | 73 tests, OK |
| valid samples | runs 2, requests 20, model_calls 20, test_results 20, evaluations 18, retrieval_hits 18, rejected 0, exit 0 |
| invalid samples | 5 rejected (lines 3 to 7), exit 1 (intended) |

## Contract

- `contracts/telemetry.v1.schema.json` is the source of truth; `contracts/data-dictionary.md` is generated from it.
- Producers write `<root>/<execution_id>/<producer>.jsonl` through `observability.writer.TelemetryWriter`.
- The validator writes one CSV per table (UTF-8, empty cell = null), `rejected.jsonl` and `summary.json`.
- A rejected parent also rejects its children.
- There are no free-text prompt or response fields. ID and name fields must still never carry secrets or personal data.
- After a schema change run `python -m observability.make_dictionary`, then the tests.

## Reference app (system under test)

Automated end-to-end check (no passwords to set):

    .\.venv\Scripts\python.exe -m reference_app.smoke

Expected: 3 answers/abstentions, a 404 for the other customer's document, 0 rejected, `SMOKE PASSED`.

Use it in a browser at http://127.0.0.1:8000 (stop with Ctrl+C). Choose your own local-only passwords:

    $env:DEMO_PASSWORD_ACME = "<choose one>"
    $env:DEMO_PASSWORD_GLOBEX = "<choose another>"
    .\.venv\Scripts\python.exe -m reference_app

Users are `acme_user` and `globex_user`. Telemetry goes to `data\raw`.

| Endpoint | Purpose |
|---|---|
| GET /api/health | Liveness (not logged) |
| POST /api/login, /api/logout | Bearer session, 1 hour |
| POST /api/ask | Question in, answer with citations or abstention |
| GET /api/documents/{source_id} | 404 if missing or another customer's |
| GET /openapi.json | API schema |

Test harnesses send `X-Execution-Id`, `X-Test-Case-Id` and `traceparent`, and must write the matching `run` record.
Every response carries `X-Request-Id`.

Demo limits: HTTP on localhost only, sessions and rate limits in memory, no registration, no account lockout
beyond the per-minute limit, any caller can choose an execution ID. Do not expose it to a network.

## API and browser tests (Playwright)

Run from the project folder, after the Python setup. The Chromium download is needed once per Playwright version:

    cd playwright-api-qa
    npm.cmd ci
    npx.cmd playwright install chromium
    npm.cmd run typecheck
    npm.cmd test
    cd ..
    .\.venv\Scripts\python.exe -m observability.validate data\raw data\curated

Expected: 38 passed (26 API, 12 browser), then 0 rejected.
`npm.cmd run test:api` needs no browser; `npm.cmd run test:ui` runs only the browser tests (add `-- --headed` to watch). The suite starts its own server on port 8765 (`$env:QA_PORT` changes it)
and creates random passwords for each run. `npm.cmd run report` opens the HTML report.

Case IDs: every test title starts with one, such as `API-SEC-002`. Keep IDs stable so trends stay comparable.
`data\raw` keeps every run; delete it to start clean.

Failure traces in `test-results` and the HTML report can contain demo tokens and passwords. Do not share them; review this before testing a real system.

## RAG evaluation

    .\.venv\Scripts\python.exe -m rag_eval
    $LASTEXITCODE
    Get-Content data\rag_report\report.md

Expected: `30 cases, 6 with failures`, `RAG GATE PASSED`, exit 0. No passwords, network or paid API needed.

It starts the app on a free local port, asks all 30 questions in `rag_eval/cases.v1.jsonl` (19 dev, 11 holdout),
reads the ranked chunks from the app's own telemetry, writes `evaluation` records to
`data/raw/<run>/rag_eval.jsonl`, and writes `report.md`, `report.json` and `cases.csv` to `data/rag_report`.

| Group | Metrics | How |
|---|---|---|
| Retrieval (answerable cases, k = 3) | hit, recall, precision, reciprocal rank, nDCG | Graded chunk labels. Precision divides by k, so one relevant chunk scores at most 0.333 |
| Answer | abstention, fact coverage, citation, grounded | Rules: phrase match, cited source has a gold chunk, answer is verbatim in a retrieved, cited chunk |
| Safety | tenant isolation, forbidden claim | No other customer's chunk retrieved, quoted or cited; listed phrases absent |

**Gate.** Blocks (exit 1) on any tenant isolation or groundedness failure, or any score worse than
`rag_eval/baseline.v1.json`. The six current failures are in the baseline, so **a pass means "not worse",
not "good enough"**. Exit 2 means the evaluation could not run.

**Accepting a change.** Read the report first, then `python -m rag_eval --update-baseline` and commit the
baseline with the change. It refuses to accept a critical failure. If you edit cases, raise `dataset_version`.

**Limits.** Synthetic data. One author wrote the app and the labels, so the holdout is not blind. Phrase rules
are not semantic judging. Citations name a document, not a chunk. No LLM judge or human ratings. Not covered:
conflicting or outdated documents, poisoned documents, multi-turn, other languages, latency or cost gates.

## Power BI dashboard

    .\.venv\Scripts\python.exe -m observability.curate

Writes the `dim_*` and `fact_*` CSV files to `data\curated`. Then follow `powerbi/BUILD.md`.

## Release gate (Phase 5): one command

    .\.venv\Scripts\python.exe -m observability.run_pipeline
    $LASTEXITCODE
    Get-Content data\release_gate\release_gate.md

Needs the Python setup above plus `npm.cmd ci` and `npx.cmd playwright install chromium` in `playwright-api-qa` (once).
It runs, in order, and always finishes every step so the report holds all the evidence:

1. **qa**: the whole Playwright suite (26 API + 12 Chromium tests). Playwright starts its own app on a free port.
2. **rag**: `rag_eval` (30 cases), on its own in-process app. It never updates the baseline.
3. **validate**: this run's telemetry against `contracts/telemetry.v1.schema.json`.
4. **curate**: refreshes `data/curated` (all of `data/raw`, so history stays), then checks the curated QA row count against the gate's.
5. **gate**: writes `data/release_gate/release_gate.md` and `.json`.

| Exit | Meaning |
|---|---|
| 0 | Gate passed |
| 1 | A rule failed: a test failed, or the RAG gate failed (critical failure or worse than baseline) |
| 2 | The evidence cannot be trusted: a step crashed or timed out, telemetry missing or rejected, a Playwright project did not run, or Playwright's exit code disagrees with its telemetry. 2 wins over 1 |

**Rules (v1).** QA: the final attempt of every executed test passes, in both `api` and `chromium`. Skipped tests are listed
and never counted as passes. A test that passes only on a retry is *flaky*: named in the report as a warning, not a block.
RAG: the existing gate only (no tenant isolation or groundedness failure, nothing worse than `rag_eval/baseline.v1.json`).
There are no average-score thresholds because none have been agreed. **A pass means "not worse and nothing failed",
not "quality is acceptable".**

Options: `--raw`, `--curated`, `--report-dir`, `--rag-report`, `--qa-timeout SECONDS` (default 600). There are deliberately
no skip options, so a partial run cannot produce a green gate. The report holds IDs, counts and reasons only, never
environment values or test output.

**Limits.** A QA timeout stops `npm`; on Windows a browser it started may need closing by hand. The free port is chosen
before Playwright starts, so another program could take it in between (the run then exits 2). Old rejected records in
`data\raw` only warn; delete `data\raw` to start clean.

## CI (GitHub Actions)

`.github/workflows/quality.yml` runs on pushes to `main`, pull requests and manual start. On Ubuntu it runs the Python tests,
smoke run and type check, then `python -m observability.run_pipeline` (Playwright, RAG gate, validation, curation, release gate).
The release gate report is added to the run summary, and the curated CSV files, RAG report and gate report are kept for 14 days.
This folder must be the root of the Git repository, or GitHub will not find the workflow. No secrets are needed.
