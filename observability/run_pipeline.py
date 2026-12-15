"""Run QA, RAG evaluation, telemetry validation, curation and the release gate in one go.

Usage: python -m observability.run_pipeline [--raw DIR] [--curated DIR] [--report-dir DIR]
                                            [--rag-report DIR] [--qa-timeout SECONDS]
Exit code: 0 gate passed, 1 a rule failed, 2 the evidence could not be produced or trusted.

Every step runs even if an earlier one failed, so the report shows all the evidence.
The app is started by each suite itself: Playwright's webServer for the QA tests and an
in-process server for rag_eval. This runner never updates the RAG baseline and has no
skip options; a partial run cannot produce a green gate.
"""
import argparse
import contextlib
import csv
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

from rag_eval import run as rag_run

from . import curate, release_gate
from .contract import ROOT
from .validate import validate
from .writer import new_id, utc_now


class StepError(Exception):
    """A step could not run. The message is written to the report, so keep it free of secrets."""


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run_playwright(raw, execution_id, port, timeout, project_dir=None):
    """Runs the whole Playwright suite (api and chromium). Returns its exit code."""
    project_dir = Path(project_dir or ROOT / "playwright-api-qa")
    npm = shutil.which("npm.cmd" if sys.platform == "win32" else "npm")
    if not npm:
        raise StepError("npm was not found on PATH")
    if not (project_dir / "node_modules").is_dir():
        raise StepError("playwright-api-qa/node_modules is missing; run npm ci there first "
                        "(npm.cmd ci on Windows)")
    env = {**os.environ, "QA_EXECUTION_ID": execution_id, "QA_PORT": str(port),
           "TELEMETRY_DIR": str(Path(raw).resolve()), "PYTHON": sys.executable}
    try:
        return subprocess.run([npm, "run", "test"], cwd=project_dir, env=env,
                              timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        raise StepError(f"Playwright did not finish within {timeout} seconds") from None
    except OSError as error:
        raise StepError(f"could not start npm: {error.strerror or type(error).__name__}") from None


def run_rag(raw, out):
    """Never passes update_baseline: accepting a new baseline is a reviewed, manual act."""
    return rag_run.run(raw=raw, out=out)


def _guarded(fn, *args):
    """Returns (value, None) or (None, problem text)."""
    try:
        return fn(*args), None
    except StepError as error:
        return None, str(error)
    except Exception as error:  # the report must still be written
        return None, f"{type(error).__name__}: {str(error)[:200]}"


def _inspect(raw, name, execution_id, errors):
    """Validate one run folder. Returns (accepted records or None, telemetry entry)."""
    folder = Path(raw) / execution_id
    entry = {"execution_id": execution_id, "accepted": {}, "rejected": 0}
    if not folder.is_dir() or not any(folder.rglob("*.jsonl")):
        errors.append(f"telemetry: no {name} telemetry was written for {execution_id}")
        return None, entry
    accepted, rejected = validate(folder)
    entry["accepted"] = {kind: len(rows) for kind, rows in accepted.items()}
    entry["rejected"] = len(rejected)
    entry["rejected_examples"] = rejected[:5]  # file, line and reasons; never field values
    if rejected:
        errors.append(f"telemetry: {len(rejected)} {name} record(s) rejected by the contract")
        return None, entry
    return accepted, entry


def _curated_final_tests(curated, execution_id):
    with (Path(curated) / "fact_test_results.csv").open(encoding="utf-8", newline="") as handle:
        return sum(row["execution_id"] == execution_id and row["is_final_attempt"] == "1"
                   for row in csv.DictReader(handle))


def run_pipeline(raw="data/raw", curated="data/curated", report_dir="data/release_gate",
                 rag_report="data/rag_report", qa_timeout=600,
                 qa_runner=run_playwright, rag_runner=run_rag):
    """Runs everything, writes the report, returns it. qa_runner and rag_runner can be replaced
    in tests: qa_runner(raw, execution_id, port, timeout) -> exit code;
    rag_runner(raw, out) -> rag_eval result dict."""
    raw = Path(raw)
    started = utc_now()
    steps, errors, warnings = [], [], []
    qa_id = "run_qa_" + uuid.uuid4().hex

    def step(name, status, began, exit_code=None, detail="", add_error=True):
        steps.append({"name": name, "status": status, "exit_code": exit_code,
                      "seconds": round(time.monotonic() - began, 1), "detail": detail})
        if status == "error" and add_error:
            errors.append(f"{name}: {detail}")

    began = time.monotonic()
    qa_exit, problem = _guarded(lambda: qa_runner(raw, qa_id, free_port(), qa_timeout))
    step("qa", "error" if problem else "ok" if qa_exit == 0 else "failed", began,
         qa_exit, problem or ("all tests passed" if qa_exit == 0 else "see the QA table"))

    began = time.monotonic()
    rag, problem = _guarded(rag_runner, raw, rag_report)
    step("rag", "error" if problem else "ok" if rag["gate"] == "pass" else "failed", began,
         detail=problem or f"gate {rag['gate']}, {rag['cases']} cases")

    began = time.monotonic()
    before, telemetry, qa = len(errors), {}, None
    if steps[0]["status"] != "error":
        accepted, telemetry["qa"] = _inspect(raw, "QA", qa_id, errors)
        if accepted is not None:
            qa = release_gate.qa_summary(accepted["test_result"])
            mismatch = release_gate.check_exit_code(qa_exit, qa)
            if mismatch:
                errors.append(mismatch)
    if rag is not None:
        _, telemetry["rag"] = _inspect(raw, "RAG", rag["execution_id"], errors)
    found = len(errors) - before  # the problems themselves are listed in the report
    step("validate", "error" if found else "ok", began,
         detail=f"{found} problem(s), listed below" if found
         else "this run's telemetry matches the contract", add_error=False)

    began = time.monotonic()
    sink = io.StringIO()
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        code, problem = _guarded(curate.main, ["--raw", str(raw), "--out", str(curated)])
    curation = None
    if not problem and code in (0, 1):
        summary = json.loads((Path(curated) / "curation_summary.json").read_text(encoding="utf-8"))
        curation = {"rows": summary["rows"], "rejected": summary["rejected"]}
        if qa is not None and _curated_final_tests(curated, qa_id) != qa["total"]:
            errors.append("curation: curated QA rows do not match the gate's QA count")
    if code == 1:
        warnings.append(f"curation: {curation['rejected']} record(s) rejected somewhere under "
                        f"{raw} (older runs?); run observability.validate for the reasons")
    step("curate", "error" if problem or code not in (0, 1) else "warning" if code == 1 else "ok",
         began, code, problem or ("no accepted runs to curate" if code not in (0, 1) else
                                  f"tables written to {curated}"))

    rag_view = None if rag is None else {key: rag[key] for key in
                                         ("gate", "gate_reasons", "cases",
                                          "cases_with_failures", "execution_id")}
    verdict = release_gate.decide(qa, rag_view, errors, warnings)
    report = {"pipeline_id": new_id("pipe"), "started_at_utc": started,
              "ended_at_utc": utc_now(),
              "environment": os.environ.get("APP_ENV", "ci" if os.environ.get("CI") else "local"),
              "git_commit": os.environ.get("GITHUB_SHA"), "steps": steps, "qa": qa,
              "rag": rag_view, "telemetry": telemetry, "curation": curation, **verdict}
    release_gate.write(report, report_dir)
    return report


def main(argv=None, **runners):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", default="data/raw")
    parser.add_argument("--curated", default="data/curated")
    parser.add_argument("--report-dir", default="data/release_gate")
    parser.add_argument("--rag-report", default="data/rag_report")
    parser.add_argument("--qa-timeout", type=int, default=600, metavar="SECONDS")
    args = parser.parse_args(argv)
    report = run_pipeline(args.raw, args.curated, args.report_dir, args.rag_report,
                          args.qa_timeout, **runners)
    for s in report["steps"]:
        print(f"{s['name']:<9}{s['status']:<9}{s['detail']}")
    for reason in report["errors"] + report["failures"]:
        print("  -", reason)
    for warning in report["warnings"]:
        print("  warning:", warning)
    print(f"RELEASE GATE {report['verdict'].upper()} (exit {report['exit_code']}). "
          f"Report: {Path(args.report_dir) / 'release_gate.md'}")
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
