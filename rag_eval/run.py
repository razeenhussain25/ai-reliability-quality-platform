"""Runs every golden case against the reference app over HTTP and scores it.

Usage: python -m rag_eval [--update-baseline]
Exit code: 0 gate passed, 1 gate failed, 2 the evaluation itself could not run.
"""
import argparse
import json
import os
import secrets
import sys
from pathlib import Path

from observability.validate import validate
from observability.writer import TelemetryWriter, new_id, utc_now
from reference_app import retrieval
from reference_app.app import create_app
from reference_app.server import call, running

from . import dataset, gate, report
from .metrics import METRICS, answer_scores, retrieval_scores

BASELINE = Path(__file__).parent / "baseline.v1.json"
EVALUATOR_VERSION = "rag-eval-1.0.0"


class EvaluationError(Exception):
    pass


def collect(cases, raw, execution_id):
    """Ask every question; return {case_id: (request_id, response)}."""
    passwords = {f"{t}_user": secrets.token_urlsafe(12) for t in ("acme", "globex")}
    answers = {}
    app = create_app(passwords, raw, rate_limit=len(cases) + 10)
    with running(app) as base:
        tokens = {}
        for user, password in passwords.items():
            status, body, _ = call(f"{base}/api/login",
                                   {"username": user, "password": password},
                                   headers={"X-Execution-Id": execution_id})
            if status != 200:
                raise EvaluationError(f"login failed: {status}")
            tokens[body["tenant"]] = body["token"]
        for case in cases:
            status, body, headers = call(
                f"{base}/api/ask", {"question": case["question"]}, tokens[case["tenant"]],
                headers={"X-Execution-Id": execution_id, "X-Test-Case-Id": case["case_id"]})
            if status != 200:
                raise EvaluationError(f"{case['case_id']}: HTTP {status}")
            answers[case["case_id"]] = (headers["X-Request-Id"], body)
    return answers


def observed_hits(run_dir, answers):
    """Ranked chunks as the application logged them, not recomputed here."""
    records = [json.loads(line) for line in
               (run_dir / "reference_app.jsonl").read_text(encoding="utf-8").splitlines()]
    logged = {r["request_id"] for r in records if r["event_type"] == "request"}
    observed = {}
    for case_id, (request_id, response) in answers.items():
        if request_id not in logged:
            raise EvaluationError(f"{case_id}: request is missing from telemetry")
        hits = sorted((r["rank"], r["chunk_id"]) for r in records
                      if r["event_type"] == "retrieval_hit" and r["request_id"] == request_id)
        if not hits and not response["abstained"]:
            raise EvaluationError(f"{case_id}: answered but no retrieval was logged")
        observed[case_id] = ([chunk for _, chunk in hits], response)
    return observed


def run(raw="data/raw", out="data/rag_report", baseline_path=BASELINE, update_baseline=False):
    cases = dataset.load()
    chunks = dataset.corpus()
    meta = {"dataset_version": cases[0]["dataset_version"],
            "dataset_hash": dataset.digest(cases),
            "corpus_hash": dataset.digest(retrieval.DOCS),
            "evaluator_version": EVALUATOR_VERSION,
            "execution_id": new_id("run")[:36]}
    execution_id = meta["execution_id"]
    writer = TelemetryWriter(raw, execution_id, "rag_eval")
    writer.write("run", module_name="rag_evaluation", application_id="demo_support",
                 environment=os.environ.get("APP_ENV", "ci" if os.environ.get("CI") else "local"),
                 application_version=os.environ.get("APPLICATION_VERSION", "0.1.0"),
                 git_commit=os.environ.get("GITHUB_SHA"), started_at_utc=utc_now())

    answers = collect(cases, raw, execution_id)
    observed = observed_hits(Path(raw) / execution_id, answers)
    results = {}
    for case in cases:
        name = case["case_id"]
        ranked, response = observed[name]
        results[name] = {**retrieval_scores(ranked, case["relevance"]),
                         **answer_scores(case, response, ranked, chunks)}
        for metric, (group, evaluator, k) in METRICS.items():
            score = results[name][metric]
            writer.write("evaluation", evaluation_id=new_id("eval")[:36],
                         request_id=answers[name][0], test_case_id=name, test_suite="rag_golden",
                         metric_group=group, metric_name=metric,
                         score_status="not_scored" if score is None else "scored", score=score,
                         scale_min=0, scale_max=1, higher_is_better=True, k=k,
                         evaluator_type=evaluator, evaluator_version=EVALUATOR_VERSION,
                         dataset_version=meta["dataset_version"])

    _, rejected = validate(Path(raw) / execution_id)
    if rejected:
        raise EvaluationError(f"{len(rejected)} telemetry records rejected")

    if update_baseline:
        critical = gate.critical_failures(results)
        if critical:
            raise EvaluationError("refusing to baseline a critical failure: " + critical[0])
        stored = {key: meta[key] for key in ("dataset_version", "dataset_hash", "corpus_hash")}
        stored["scores"] = results
        Path(baseline_path).write_text(json.dumps(stored, indent=1) + "\n",
                                       encoding="utf-8", newline="\n")
    path = Path(baseline_path)
    baseline = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    reasons = gate.evaluate(results, meta, baseline)
    result = report.build(cases, observed, results, meta, reasons)
    report.write(result, cases, out)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--update-baseline", action="store_true",
                        help="accept the current scores as the new reference")
    args = parser.parse_args(argv)
    try:
        result = run(update_baseline=args.update_baseline)
    except (EvaluationError, ValueError, OSError) as error:
        print(f"EVALUATION ERROR: {error}", file=sys.stderr)
        return 2
    print(f"{result['cases']} cases, {result['cases_with_failures']} with failures. "
          "Report: data/rag_report/report.md")
    for reason in result["gate_reasons"]:
        print(" ", reason)
    print("RAG GATE PASSED" if result["gate"] == "pass" else "RAG GATE FAILED")
    return 0 if result["gate"] == "pass" else 1
