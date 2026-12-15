"""Release gate: one verdict from the QA results and the RAG gate.

Pure functions plus write(). Nothing here runs a test or reads telemetry files.

Exit codes: 0 pass, 1 a measured rule failed, 2 the evidence cannot be trusted
(a step crashed, telemetry is missing or rejected, a Playwright project did not run).
2 wins over 1.

Rules (v1). There are deliberately no average-score thresholds; none have been agreed.
  QA : the final attempt of every executed test passed, in both the api and the chromium
       project. Skipped tests are listed, never counted as passes. A test that passed only
       on a retry is flaky: reported by name, a warning, not a block.
  RAG: the existing rag_eval gate passed (no tenant isolation or groundedness failure,
       nothing worse than rag_eval/baseline.v1.json).
"""
import json
from pathlib import Path

REQUIRED_PROJECTS = ("api", "chromium")
FAILED = ("failed", "timed_out", "interrupted")
PASS, FAIL, ERROR = "pass", "fail", "error"
EXIT_CODES = {PASS: 0, FAIL: 1, ERROR: 2}


def _project(test_suite):
    return test_suite.split("/", 1)[0]


def _rate(passed, executed):
    return round(passed / executed, 4) if executed else None


def qa_summary(results):
    """results: accepted test_result records of ONE QA run, every attempt.

    Only the last attempt of each test counts. A pass after an earlier attempt is flaky
    (the same definition as observability.curate)."""
    final = {}
    for r in results:
        key = (r["test_suite"], r["test_case_id"], r["browser"])
        if key not in final or r["attempt"] > final[key]["attempt"]:
            final[key] = r
    projects = {}
    for r in sorted(final.values(),
                    key=lambda r: (r["test_suite"], r["test_case_id"], r["browser"] or "")):
        p = projects.setdefault(_project(r["test_suite"]), {
            "total": 0, "passed": 0, "failed": 0, "skipped": 0,
            "failed_ids": [], "flaky_ids": [], "skipped_ids": []})
        status, case = r["test_status"], r["test_case_id"]
        p["total"] += 1
        if status == "passed":
            p["passed"] += 1
            if r["attempt"] > 1:
                p["flaky_ids"].append(case)
        elif status == "skipped":
            p["skipped"] += 1
            p["skipped_ids"].append(case)
        else:  # failed, timed_out, interrupted
            p["failed"] += 1
            p["failed_ids"].append(case)
    for p in projects.values():
        p["executed"] = p["total"] - p["skipped"]
        p["pass_rate"] = _rate(p["passed"], p["executed"])
    total = {key: sum(p[key] for p in projects.values())
             for key in ("total", "executed", "passed", "failed", "skipped")}
    return {**total, "flaky": sum(len(p["flaky_ids"]) for p in projects.values()),
            "pass_rate": _rate(total["passed"], total["executed"]), "projects": projects}


def check_exit_code(exit_code, qa):
    """The test runner's own exit code must agree with the telemetry. None means it agrees."""
    if exit_code == 0 and qa["failed"]:
        return f"qa: Playwright exited 0 but the telemetry records {qa['failed']} failed test(s)"
    if exit_code != 0 and not qa["failed"]:
        return f"qa: Playwright exited {exit_code} but the telemetry records no failed test"
    return None


def decide(qa, rag, errors=(), warnings=()):
    """qa: qa_summary() or None. rag: {gate, gate_reasons, ...} or None.
    errors/warnings: strings the pipeline already found. Returns the verdict."""
    errors, warnings, failures = list(errors), list(warnings), []
    if qa is None:
        errors.append("qa: no results to evaluate")
    else:
        for project in REQUIRED_PROJECTS:
            if qa["projects"].get(project, {}).get("executed", 0) == 0:
                errors.append(f"qa: no executed tests in project {project}")
        for project, p in sorted(qa["projects"].items()):
            if p["failed_ids"]:
                failures.append(f"qa: {p['failed']} failed in {project}: "
                                + ", ".join(p["failed_ids"]))
            if p["flaky_ids"]:
                warnings.append(f"qa: flaky in {project} (passed only on a retry): "
                                + ", ".join(p["flaky_ids"]))
            if p["skipped_ids"]:
                warnings.append(f"qa: skipped in {project}, not counted as passed: "
                                + ", ".join(p["skipped_ids"]))
    if rag is None:
        errors.append("rag: no result to evaluate")
    elif rag["gate"] != "pass":
        failures += [f"rag: {reason}" for reason in rag["gate_reasons"]] or ["rag: gate failed"]
    verdict = ERROR if errors else FAIL if failures else PASS
    return {"verdict": verdict, "exit_code": EXIT_CODES[verdict],
            "errors": errors, "failures": failures, "warnings": warnings}


def _cell(value):
    """Markdown table cell: one line, no pipes."""
    return str(value if value is not None else "").replace("|", "/").replace("\n", " ")


def _percent(value):
    return "n/a" if value is None else f"{value * 100:.1f}%"


def markdown(report):
    verdict = report["verdict"]
    lines = [
        "# Release gate report", "",
        f"Verdict: **{verdict.upper()}** (exit {report['exit_code']})", "",
        f"Pipeline {report['pipeline_id']}, environment {report['environment']}, "
        f"commit {report.get('git_commit') or 'n/a'}, started {report['started_at_utc']}, "
        f"ended {report['ended_at_utc']}.", "",
        "A pass means: no failed test, no critical RAG failure and nothing worse than the "
        "committed RAG baseline. It is not a claim that quality is acceptable. "
        "Synthetic data, rule-based RAG scoring.", "",
        "## Steps", "", "| Step | Status | Exit | Seconds | Detail |", "|---|---|---|---|---|"]
    lines += [f"| {_cell(s['name'])} | {_cell(s['status'])} | {_cell(s['exit_code'])} "
              f"| {s['seconds']} | {_cell(s['detail'])} |" for s in report["steps"]]
    qa = report.get("qa")
    lines += ["", "## QA (Playwright, final attempt of each test)", ""]
    if qa is None:
        lines.append("No QA results.")
    else:
        lines += ["| Project | Tests | Passed | Failed | Skipped | Flaky | Pass rate |",
                  "|---|---|---|---|---|---|---|"]
        for name, p in sorted(qa["projects"].items()):
            lines.append(f"| {name} | {p['total']} | {p['passed']} | {p['failed']} "
                         f"| {p['skipped']} | {len(p['flaky_ids'])} | {_percent(p['pass_rate'])} |")
        lines.append(f"| all | {qa['total']} | {qa['passed']} | {qa['failed']} "
                     f"| {qa['skipped']} | {qa['flaky']} | {_percent(qa['pass_rate'])} |")
    rag = report.get("rag")
    lines += ["", "## RAG evaluation", ""]
    if rag is None:
        lines.append("No RAG result.")
    else:
        lines.append(f"Gate: **{rag['gate'].upper()}**. Cases: {rag['cases']}, with at least one "
                     f"failure: {rag['cases_with_failures']} (see data/rag_report/report.md). "
                     "Failures already in the baseline do not block.")
    lines += ["", "## Telemetry and curation", ""]
    for name, t in sorted(report.get("telemetry", {}).items()):
        accepted = ", ".join(f"{k} {v}" for k, v in t["accepted"].items() if v) or "nothing"
        lines.append(f"- {name} run {t['execution_id']}: accepted {accepted}; "
                     f"rejected {t['rejected']}.")
        for example in t.get("rejected_examples", []):
            lines.append(f"  - {example['file']} line {example['line']}: "
                         + "; ".join(example["reasons"]))
    curation = report.get("curation")
    lines.append("- curation: " + ("not run." if curation is None else
                 f"{sum(curation['rows'].values())} rows in {len(curation['rows'])} tables, "
                 f"{curation['rejected']} rejected record(s) in all of data/raw."))
    for title, key in (("Cannot be trusted (exit 2)", "errors"),
                       ("Blocking (exit 1)", "failures"), ("Warnings", "warnings")):
        if report[key]:
            lines += ["", f"## {title}", ""] + [f"- {_cell(item)}" for item in report[key]]
    return "\n".join(lines) + "\n"


def write(report, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "release_gate.json").write_text(json.dumps(report, indent=2) + "\n",
                                           encoding="utf-8", newline="\n")
    (out / "release_gate.md").write_text(markdown(report), encoding="utf-8", newline="\n")
    return out / "release_gate.md"
