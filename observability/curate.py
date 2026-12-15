"""Build the Power BI star schema from validated telemetry.

Usage: python -m observability.curate [--raw DIR] [--out DIR] [--include-samples]
Exit code: 0 all accepted, 1 something rejected (tables still written), 2 nothing to read.
"""
import argparse
import csv
import json
import sys
from datetime import date, timedelta
from pathlib import Path

from rag_eval import dataset
from rag_eval.metrics import METRICS
from rag_eval.report import PASS_FAIL

from .contract import ROOT
from .validate import validate

SAMPLES = ROOT / "contracts" / "samples" / "valid"
RUN_TYPES = {"playwright_api_qa": "qa", "rag_evaluation": "rag_eval", "application": "application"}
# The table whose rows make a run eligible to be the "latest" of its type.
PRIMARY_FACT = {"qa": "fact_test_results", "rag_eval": "fact_evaluations",
                "application": "fact_requests", "synthetic_sample": "fact_requests"}

# Column order and Power Query type of every table. powerbi/queries.pq must match.
COLUMNS = {
    "dim_run": "execution_id:text run_label:text run_type:text module_name:text environment:text "
               "application_id:text application_version:text git_commit:text data_origin:text "
               "started_at_utc:datetime is_latest:int",
    "dim_date": "date:date year:int month_number:int month:text day:int",
    "dim_case": "case_key:text case_id:text dataset_version:text split:text intent:text "
                "risk_tier:text tenant:text expected_behavior:text",
    "dim_metric": "metric_name:text metric_label:text metric_group:text is_gate_metric:int "
                  "sort_order:int",
    "fact_requests": "request_id:text execution_id:text date:date event_at_utc:datetime "
                     "endpoint:text status:text is_success:int error_category:text "
                     "latency_ms:number test_case_id:text data_origin:text",
    "fact_model_calls": "call_id:text request_id:text execution_id:text date:date provider:text "
                        "model:text status:text retry_index:int latency_ms:number input_tokens:int "
                        "output_tokens:int estimated_cost:number actual_cost:number currency:text "
                        "price_version:text data_origin:text",
    "fact_test_results": "result_id:text execution_id:text date:date test_suite:text "
                         "test_layer:text test_case_id:text browser:text attempt:int "
                         "test_status:text is_final_attempt:int outcome:text duration_ms:number "
                         "error_category:text",
    "fact_evaluations": "evaluation_id:text execution_id:text date:date request_id:text "
                        "test_suite:text test_case_id:text case_key:text metric_name:text "
                        "score_status:text score:number k:int evaluator_type:text "
                        "evaluator_version:text dataset_version:text is_failure:int",
}
COLUMNS = {table: [tuple(c.split(":")) for c in spec.split()] for table, spec in COLUMNS.items()}


def load(folders):
    records = {kind: [] for kind in
               ("run", "request", "model_call", "test_result", "evaluation", "retrieval_hit")}
    rejected = []
    for folder in folders:
        accepted, bad = validate(folder)
        for kind, rows in accepted.items():
            records[kind] += rows
        rejected += bad
    return records, rejected


def _time(text):
    return text[:19].replace("T", " ")


def _facts(records):
    def base(r):
        return {**r, "date": r["event_timestamp_utc"][:10]}

    requests = [{**base(r), "event_at_utc": _time(r["event_timestamp_utc"]),
                 "is_success": int(r["status"] == "success")} for r in records["request"]]
    calls = [base(r) for r in records["model_call"]]

    def test_key(r):
        return r["execution_id"], r["test_suite"], r["test_case_id"], r["browser"]

    last = {}
    for r in records["test_result"]:
        last[test_key(r)] = max(r["attempt"], last.get(test_key(r), 0))
    tests = []
    for r in records["test_result"]:
        status = r["test_status"]
        outcome = ("flaky" if status == "passed" and r["attempt"] > 1
                   else "failed" if status in ("failed", "timed_out", "interrupted") else status)
        layer = r["test_suite"].split("/")[0] if "/" in r["test_suite"] else "other"
        tests.append({**base(r), "test_layer": layer, "outcome": outcome,
                      "is_final_attempt": int(r["attempt"] == last[test_key(r)])})

    evaluations = []
    for r in records["evaluation"]:
        golden = r["test_suite"] == "rag_golden"
        failed = (golden and r["metric_name"] in PASS_FAIL
                  and r["score"] is not None and r["score"] < 1)
        evaluations.append({
            **base(r), "is_failure": int(failed),
            "case_key": f"{r['dataset_version']}|{r['test_case_id']}" if golden else None})
    return {"fact_requests": requests, "fact_model_calls": calls,
            "fact_test_results": tests, "fact_evaluations": evaluations}


def _runs(records, facts):
    used = {r["execution_id"] for rows in facts.values() for r in rows}
    runs = []
    for r in records["run"]:
        if r["execution_id"] not in used:
            continue  # e.g. the app's own start-up run when a harness supplied all the IDs
        kind = ("synthetic_sample" if r["producer"] == "sample_generator"
                else RUN_TYPES[r["module_name"]])
        started = _time(r["started_at_utc"])
        runs.append({**r, "run_type": kind, "started_at_utc": started, "is_latest": 0,
                     "run_label": f"{started[:16]} {r['execution_id'][-6:]}"})
    latest = {}
    for r in sorted(runs, key=lambda item: (item["started_at_utc"], item["execution_id"])):
        if any(f["execution_id"] == r["execution_id"] for f in facts[PRIMARY_FACT[r["run_type"]]]):
            latest[(r["run_type"], r["environment"], r["application_id"])] = r
    for r in latest.values():
        r["is_latest"] = 1
    return runs


def _dates(facts):
    seen = sorted({r["date"] for rows in facts.values() for r in rows})
    if not seen:
        return []
    day, end = date.fromisoformat(seen[0]), date.fromisoformat(seen[-1])
    rows = []
    while day <= end:
        rows.append({"date": day.isoformat(), "year": day.year, "month_number": day.month,
                     "month": day.isoformat()[:7], "day": day.day})
        day += timedelta(days=1)
    return rows


def _metrics(evaluations):
    names = list(METRICS)
    names += sorted({r["metric_name"] for r in evaluations} - set(names))
    groups = {r["metric_name"]: r["metric_group"] for r in evaluations}
    groups.update({name: value[0] for name, value in METRICS.items()})
    return [{"metric_name": n, "metric_label": n.replace("_", " ").replace(" at k", "@k").title(),
             "metric_group": groups[n], "is_gate_metric": int(n in PASS_FAIL),
             "sort_order": i} for i, n in enumerate(names, 1)]


def build(records):
    """records: accepted telemetry by event type. Returns {table: rows}."""
    facts = _facts(records)
    cases = [{**c, "case_key": f"{c['dataset_version']}|{c['case_id']}"} for c in dataset.load()]
    return {"dim_run": _runs(records, facts), "dim_date": _dates(facts), "dim_case": cases,
            "dim_metric": _metrics(facts["fact_evaluations"]), **facts}


def percentile(values, q):
    """Linear interpolation, the same definition as DAX PERCENTILE.INC."""
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return round(ordered[low] + (ordered[high] - ordered[low]) * (position - low), 3)


def expected_kpis(tables):
    """Values the Power BI cards must show with the report's default filters."""
    measured = [r for r in tables["dim_run"] if r["data_origin"] == "measured"]
    ids = {r["execution_id"] for r in measured}
    latest = {kind: {r["execution_id"] for r in measured
                     if r["run_type"] == kind and r["is_latest"]} for kind in ("qa", "rag_eval")}
    asks = [r["latency_ms"] for r in tables["fact_requests"]
            if r["execution_id"] in ids and r["endpoint"] == "POST /api/ask" and r["is_success"]]
    tests = [r for r in tables["fact_test_results"]
             if r["execution_id"] in latest["qa"] and r["is_final_attempt"]
             and r["outcome"] != "skipped"]
    passed = sum(r["outcome"] in ("passed", "flaky") for r in tests)
    evals = [r for r in tables["fact_evaluations"] if r["execution_id"] in latest["rag_eval"]]
    scores = {}
    for r in evals:
        if r["score"] is not None:
            scores.setdefault(r["metric_name"], []).append(r["score"])
    calls = [r for r in tables["fact_model_calls"] if r["execution_id"] in ids]
    return {
        "latency_successful_ask_all_measured_runs": {
            "samples": len(asks), "p50_ms": percentile(asks, 0.5),
            "p95_ms": percentile(asks, 0.95)},
        "qa_latest_run": {"tests_executed": len(tests), "tests_passed": passed,
                          "pass_rate": round(passed / len(tests), 4) if tests else None},
        "rag_latest_run": {
            "cases": len({r["case_key"] for r in evals}),
            "cases_with_failures": len({r["case_key"] for r in evals if r["is_failure"]}),
            "mean_scores": {n: round(sum(v) / len(v), 4) for n, v in sorted(scores.items())}},
        "cost_all_measured_runs": {
            "model_calls": len(calls),
            "calls_with_tokens": sum(r["input_tokens"] is not None for r in calls),
            "calls_with_estimated_cost": sum(r["estimated_cost"] is not None for r in calls)},
    }


def write(tables, out):
    out.mkdir(parents=True, exist_ok=True)
    for table, spec in COLUMNS.items():
        names = [name for name, _ in spec]
        key = names[0]
        with (out / f"{table}.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(names)
            for row in sorted(tables[table], key=lambda r: (r.get("sort_order", 0), r[key])):
                writer.writerow(
                    "" if row[name] is None
                    else int(row[name]) if kind == "int" else row[name]
                    for name, kind in spec)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", default="data/raw")
    parser.add_argument("--out", default="data/curated")
    parser.add_argument("--include-samples", action="store_true",
                        help="add the SYNTHETIC sample runs, to preview token and cost visuals")
    args = parser.parse_args(argv)
    folders = [Path(args.raw)] + ([SAMPLES] if args.include_samples else [])
    records, rejected = load(folders)
    if not records["run"]:
        print(f"No accepted runs under {args.raw}. Run the tests or python -m rag_eval first.",
              file=sys.stderr)
        return 2
    tables = build(records)
    out = Path(args.out)
    write(tables, out)
    summary = {"rows": {t: len(tables[t]) for t in COLUMNS}, "rejected": len(rejected),
               "includes_synthetic_samples": args.include_samples,
               "expected_kpis": expected_kpis(tables)}
    (out / "curation_summary.json").write_text(json.dumps(summary, indent=2) + "\n",
                                               encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if rejected:
        print(f"WARNING: {len(rejected)} records rejected; run observability.validate for reasons.",
              file=sys.stderr)
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
