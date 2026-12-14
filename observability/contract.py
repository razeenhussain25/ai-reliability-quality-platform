"""Loads the telemetry contract and checks single records against it."""
import json
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "contracts" / "telemetry.v1.schema.json").read_text(encoding="utf-8"))
DEFS = SCHEMA["$defs"]
VALIDATORS = {name: Draft202012Validator(body) for name, body in DEFS.items()}


def columns(event_type):
    return list(DEFS[event_type]["properties"])


def primary_key(event_type):
    return DEFS[event_type]["x-primary-key"]


def check_record(record):
    """Return reasons the record is invalid. Reasons never echo field values."""
    if not isinstance(record, dict):
        return ["record: not a JSON object"]
    event_type = record.get("event_type")
    if not isinstance(event_type, str) or event_type not in VALIDATORS:
        return ["event_type: unknown"]
    errors = []
    for error in VALIDATORS[event_type].iter_errors(record):
        where = ".".join(str(p) for p in error.absolute_path) or "record"
        errors.append(f"{where}: {error.validator}")
    return sorted(errors) or _check_rules(record)


def _time(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _check_rules(r):
    """Rules across fields. Runs only after the schema has passed."""
    errors = []
    for field in ("event_timestamp_utc", "started_at_utc", "ended_at_utc"):
        if r.get(field):
            try:
                _time(r[field])
            except ValueError:
                errors.append(f"{field}: not a real date or time")
    if errors:
        return errors
    kind = r["event_type"]
    if kind == "run" and r["ended_at_utc"] and _time(r["ended_at_utc"]) < _time(r["started_at_utc"]):
        errors.append("ended_at_utc: before started_at_utc")
    if r.get("ttft_ms") is not None and r["ttft_ms"] > r["latency_ms"]:
        errors.append("ttft_ms: greater than latency_ms")
    if kind == "request" and (r["status"] == "success") != (r["error_category"] is None):
        errors.append("error_category: must be null only when status is success")
    if kind == "test_result":
        if r["test_status"] == "passed" and r["error_category"] is not None:
            errors.append("error_category: must be null for a passed test")
        if r["test_status"] in ("failed", "timed_out") and r["error_category"] is None:
            errors.append("error_category: required for a failed test")
    if kind == "model_call":
        has_cost = r["estimated_cost"] is not None or r["actual_cost"] is not None
        if has_cost and r["currency"] is None:
            errors.append("currency: required with a cost")
        if r["estimated_cost"] is not None and r["price_version"] is None:
            errors.append("price_version: required with estimated_cost")
    if kind == "evaluation":
        if (r["score_status"] == "scored") != (r["score"] is not None):
            errors.append("score: must be present only when score_status is scored")
        if r["scale_min"] >= r["scale_max"]:
            errors.append("scale_max: must exceed scale_min")
        elif r["score"] is not None and not r["scale_min"] <= r["score"] <= r["scale_max"]:
            errors.append("score: outside scale")
        if r["metric_name"].endswith("_at_k") and r["k"] is None:
            errors.append("k: required for an @k metric")
    return errors
