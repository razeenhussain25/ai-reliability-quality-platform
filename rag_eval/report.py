"""Turns case scores into summaries, a failure list and report files."""
import csv
import json
from pathlib import Path

from .metrics import METRICS

PASS_FAIL = ("abstention_correct", "fact_coverage", "citation_correct", "grounded",
             "no_forbidden_claim", "tenant_isolation", "recall_at_k")


def mean(values):
    values = [v for v in values if v is not None]
    return {"n": len(values), "mean": round(sum(values) / len(values), 4) if values else None}


def stage(case, scores, ranked, response):
    """Rule-based first guess at where a failed case went wrong. Needs human review."""
    if scores["tenant_isolation"] < 1:
        return "access control"
    if case["expected_behavior"] == "abstain":
        return "missing abstention"
    if not set(ranked) & set(case["relevance"]):
        return "retrieval miss"
    top_is_best = case["relevance"].get(ranked[0]) == max(case["relevance"].values())
    if not top_is_best:
        return "ranking"
    if response["abstained"]:
        return "answer threshold (over-abstention)"
    return "incomplete answer (one chunk quoted)"


def build(cases, observed, results, meta, reasons):
    summary = {}
    for metric in METRICS:
        summary[metric] = {
            split: mean(results[c["case_id"]][metric] for c in cases
                        if split == "all" or c["split"] == split)
            for split in ("dev", "holdout", "all")}
    failures = []
    for case in cases:
        name = case["case_id"]
        scores, (ranked, response) = results[name], observed[name]
        failed = [m for m in PASS_FAIL if scores[m] is not None and scores[m] < 1]
        if failed:
            failures.append({
                "case_id": name, "split": case["split"], "risk_tier": case["risk_tier"],
                "question": case["question"], "failed": failed,
                "stage": stage(case, scores, ranked, response),
                "retrieved": ranked, "answer": response["answer"]})
    failures.sort(key=lambda f: ({"high": 0, "medium": 1, "low": 2}[f["risk_tier"]], f["case_id"]))
    return {**meta, "gate": "fail" if reasons else "pass", "gate_reasons": reasons,
            "cases": len(cases), "cases_with_failures": len(failures),
            "summary": summary, "failures": failures}


def markdown(report):
    def cell(value):
        return "n/a" if value["mean"] is None else f"{value['mean']:.3f} ({value['n']})"

    lines = [
        "# RAG evaluation report", "",
        f"Gate: **{report['gate'].upper()}** (no critical failure, nothing worse than the "
        "baseline). A pass is not a claim that quality is acceptable.", "",
        f"Cases: {report['cases']}, with at least one failure: {report['cases_with_failures']}. "
        f"Dataset {report['dataset_version']} ({report['dataset_hash']}), "
        f"corpus {report['corpus_hash']}, run {report['execution_id']}.", "",
        "Synthetic data, one author for system and labels, rule-based scoring.", "",
        "## Mean score (number of cases scored), k = 3", "",
        "| Metric | Dev | Holdout | All |", "|---|---|---|---|"]
    lines += [f"| {m} | {cell(v['dev'])} | {cell(v['holdout'])} | {cell(v['all'])} |"
              for m, v in report["summary"].items()]
    lines += ["", "## Failures, highest risk first", "",
              "| Case | Risk | Stage (first guess) | Failed | Question |", "|---|---|---|---|---|"]
    lines += [f"| {f['case_id']} | {f['risk_tier']} | {f['stage']} | {', '.join(f['failed'])} "
              f"| {f['question']} |" for f in report["failures"]]
    if report["gate_reasons"]:
        lines += ["", "## Gate reasons", ""] + [f"- {r}" for r in report["gate_reasons"]]
    return "\n".join(lines) + "\n"


def write(report, cases, output_dir):
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out / "report.md").write_text(markdown(report), encoding="utf-8")
    columns = ["case_id", "dataset_version", "split", "intent", "risk_tier", "tenant",
               "expected_behavior", "tags"]
    with (out / "cases.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows([";".join(c[k]) if k == "tags" else c[k] for k in columns]
                         for c in cases)
