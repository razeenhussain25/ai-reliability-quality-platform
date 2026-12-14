# AI Reliability & Quality Engineering Platform

Phase 1: data contracts. Phase 2: reference app, API and browser tests, CI. **All knowledge base and sample data is synthetic.**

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
| unittest | 20 tests, OK |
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

## CI (GitHub Actions)

`.github/workflows/quality.yml` runs on pushes to `main`, pull requests and manual start. It runs the Python tests,
smoke run, type check, API and browser tests and telemetry validation on Ubuntu, and keeps only the curated CSV files.
This folder must be the root of the Git repository, or GitHub will not find the workflow. No secrets are needed.
