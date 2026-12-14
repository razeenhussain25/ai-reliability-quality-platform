"""Writes the SYNTHETIC sample runs. Deterministic; these are not measurements."""
import json
from pathlib import Path

from .contract import ROOT, columns

SAMPLES = ROOT / "contracts" / "samples"


def record(kind, run, number, stamp, **fields):
    r = dict.fromkeys(columns(kind))
    r.update(schema_version="1.0.0", event_id=f"evt_{run}_{number:04d}", event_type=kind,
             event_timestamp_utc=stamp, execution_id=run, producer="sample_generator",
             data_origin="synthetic")
    r.update(fields)
    return r


def sample_run(run, version, day):
    rows = []

    def add(kind, minute, **fields):
        rows.append(record(kind, run, len(rows) + 1, f"2026-01-{day:02d}T10:{minute:02d}:00Z", **fields))

    add("run", 0, module_name="rag_evaluation", application_id="demo_support", environment="local",
        application_version=version, started_at_utc=f"2026-01-{day:02d}T10:00:00Z",
        ended_at_utc=f"2026-01-{day:02d}T10:30:00Z")
    for i in range(1, 11):
        rid, case, failed = f"req_{run}_{i:02d}", f"CASE-{i:04d}", i == 10
        latency = 100 * i + (0 if day == 1 else -20)
        add("request", i, request_id=rid, trace_id=f"{day:02d}{i:030d}", test_case_id=case,
            endpoint="POST /api/ask", status="timeout" if failed else "success",
            error_category="timeout" if failed else None, latency_ms=latency)
        add("model_call", i, call_id=f"call_{run}_{i:02d}", request_id=rid, call_index=0,
            retry_index=0, provider="synthetic", model="synthetic-model-a", prompt_version="p1",
            status="timeout" if failed else "success", latency_ms=latency - 10,
            input_tokens=1000, output_tokens=None if failed else 200,
            estimated_cost=None if failed else 0.002, currency=None if failed else "USD",
            price_version=None if failed else "SYNTHETIC-v0")
        add("test_result", i, result_id=f"res_{run}_{i:02d}", test_suite="sample", test_case_id=case,
            attempt=1, test_status="failed" if failed else "passed",
            error_category="timeout" if failed else None, duration_ms=latency + 50)
        if failed:
            continue
        add("retrieval_hit", i, hit_id=f"hit_{run}_{i:02d}", request_id=rid, rank=1,
            source_id="KB-REFUNDS", chunk_id="chunk-01", relevance_grade=3 if i % 3 else 0,
            permission_decision="allowed")
        add("evaluation", i, evaluation_id=f"eval_{run}_{i:02d}", request_id=rid, test_case_id=case,
            test_suite="sample", metric_group="retrieval", metric_name="precision_at_k",
            score_status="scored", score=1.0 if i % 3 else 0.0, scale_min=0, scale_max=1,
            higher_is_better=True, k=1, evaluator_type="computed", evaluator_version="sample-1",
            dataset_version="0.0.1")
    return rows


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.writelines(json.dumps(r) + "\n" for r in rows)


def build():
    good = {"run_sample_a": sample_run("run_sample_a", "0.1.0", 1),
            "run_sample_b": sample_run("run_sample_b", "0.2.0", 2)}
    base = sample_run("run_bad", "0.1.0", 3)
    run, request = base[0], base[1]
    bad = [run, request,  # these two are valid; the five below must be rejected
           dict(request),                                                  # duplicates
           dict(request, event_id="evt_bad_1", request_id="req_bad_1", latency_ms=-1),
           dict(request, event_id="evt_bad_2", request_id="req_bad_2", execution_id="run_missing"),
           dict(request, event_id="evt_bad_3", request_id="req_bad_3", password="x"),
           dict(request, event_id="evt_bad_4", request_id="req_bad_4", status="timeout")]
    return good, bad


def main():
    good, bad = build()
    for run, rows in good.items():
        write_jsonl(SAMPLES / "valid" / run / "sample_generator.jsonl", rows)
    write_jsonl(SAMPLES / "invalid" / "run_bad" / "sample_generator.jsonl", bad)


if __name__ == "__main__":
    main()
