"""Validate every *.jsonl under a folder and export one CSV per table.

Usage: python -m observability.validate INPUT_DIR OUTPUT_DIR
Exit code: 0 all accepted, 1 something rejected, 2 nothing to read or bad arguments.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

from .contract import DEFS, check_record, columns, primary_key

# Parents come before children so that orphans can be detected.
ORDER = ["run", "request", "model_call", "test_result", "evaluation", "retrieval_hit"]
NATURAL_KEYS = {
    "model_call": ("request_id", "call_index", "retry_index"),
    "test_result": ("execution_id", "test_suite", "test_case_id", "browser", "attempt"),
    "evaluation": ("execution_id", "test_case_id", "request_id", "metric_name", "k",
                   "evaluator_type", "evaluator_version"),
    "retrieval_hit": ("request_id", "rank"),
}


def _refuse_constant(name):
    raise ValueError(name)


def read_records(input_dir):
    for path in sorted(Path(input_dir).rglob("*.jsonl")):
        source = path.relative_to(input_dir).as_posix()
        with path.open(encoding="utf-8-sig", errors="replace") as handle:
            for number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    yield source, number, json.loads(line, parse_constant=_refuse_constant)
                except ValueError:
                    yield source, number, None


def validate(input_dir):
    candidates = {name: [] for name in ORDER}
    rejected = []

    def reject(source, number, reasons):
        rejected.append({"file": source, "line": number, "reasons": reasons})

    for source, number, record in read_records(input_dir):
        errors = ["line: not valid JSON"] if record is None else check_record(record)
        if errors:
            reject(source, number, errors)
        else:
            candidates[record["event_type"]].append((source, number, record))

    accepted = {name: [] for name in ORDER}
    event_ids, keys, runs, requests = set(), set(), {}, {}
    for kind in ORDER:
        for source, number, r in candidates[kind]:
            errors = []
            key = (kind, r[primary_key(kind)])
            natural = (kind,) + tuple(r[f] for f in NATURAL_KEYS[kind]) if kind in NATURAL_KEYS else None
            if r["event_id"] in event_ids:
                errors.append("event_id: duplicate")
            if key in keys:
                errors.append(f"{primary_key(kind)}: duplicate primary key")
            if natural and natural in keys:
                errors.append("record: duplicate of an existing " + kind)
            if kind != "run":
                run = runs.get(r["execution_id"])
                if run is None:
                    errors.append("execution_id: no accepted run")
                elif run["data_origin"] != r["data_origin"]:
                    errors.append("data_origin: differs from its run")
                if r.get("request_id") is not None and kind != "request":
                    parent = requests.get(r["request_id"])
                    if parent is None or parent["execution_id"] != r["execution_id"]:
                        errors.append("request_id: no accepted request in this run")
            if errors:
                reject(source, number, errors)
                continue
            event_ids.add(r["event_id"])
            keys.add(key)
            if natural:
                keys.add(natural)
            if kind == "run":
                runs[r["execution_id"]] = r
            if kind == "request":
                requests[r["request_id"]] = r
            accepted[kind].append(r)
    return accepted, rejected


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return value


def export(accepted, rejected, output_dir):
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    for kind in ORDER:
        integers = {name for name, spec in DEFS[kind]["properties"].items()
                    if "integer" in spec["type"]}
        with (out / f"{kind}s.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns(kind))
            for r in sorted(accepted[kind], key=lambda item: item[primary_key(kind)]):
                writer.writerow(
                    _cell(int(r[c]) if c in integers and r[c] is not None else r[c])
                    for c in columns(kind))
    with (out / "rejected.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for item in rejected:
            handle.write(json.dumps(item) + "\n")
    summary = {"accepted": {k: len(v) for k, v in accepted.items()}, "rejected": len(rejected)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input_dir")
    parser.add_argument("output_dir")
    args = parser.parse_args(argv)
    if not any(Path(args.input_dir).rglob("*.jsonl")):
        print(f"No .jsonl files under {args.input_dir}", file=sys.stderr)
        return 2
    accepted, rejected = validate(args.input_dir)
    print(json.dumps(export(accepted, rejected, args.output_dir), indent=2))
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
