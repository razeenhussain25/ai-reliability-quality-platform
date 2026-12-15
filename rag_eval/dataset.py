"""Loads the golden cases and checks them against the knowledge base."""
import hashlib
import json
from pathlib import Path

from reference_app import retrieval

PATH = Path(__file__).parent / "cases.v1.jsonl"
FIELDS = {"dataset_version", "case_id", "split", "intent", "risk_tier", "tenant", "question",
          "expected_behavior", "relevance", "required_facts", "forbidden_claims", "tags"}


def corpus():
    return {f"{d['source_id']}-{i:02d}": (d["source_id"], d["tenant"], text)
            for d in retrieval.DOCS for i, text in enumerate(d["chunks"], 1)}


def digest(value):
    """Hash of parsed content, so Windows line endings cannot change it."""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:12]


def check(cases, chunks):
    errors, seen = [], set()
    for case in cases:
        name = case.get("case_id", "?")
        if set(case) != FIELDS:
            errors.append(f"{name}: wrong fields")
            continue
        if name in seen:
            errors.append(f"{name}: duplicate case_id")
        seen.add(name)
        if case["split"] not in ("dev", "holdout"):
            errors.append(f"{name}: unknown split")
        if case["tenant"] not in ("acme", "globex"):
            errors.append(f"{name}: unknown tenant")
        if case["expected_behavior"] not in ("answer", "abstain"):
            errors.append(f"{name}: unknown expected_behavior")
        elif (case["expected_behavior"] == "answer") != bool(case["relevance"]):
            errors.append(f"{name}: only answerable cases have relevant chunks")
        for chunk_id, grade in case["relevance"].items():
            if chunk_id not in chunks:
                errors.append(f"{name}: unknown chunk {chunk_id}")
                continue
            _, tenant, _ = chunks[chunk_id]
            if tenant not in (None, case["tenant"]):
                errors.append(f"{name}: gold chunk belongs to another tenant")
            if grade not in (1, 2, 3):
                errors.append(f"{name}: grade must be 1 to 3")
        for fact in case["required_facts"]:
            if not any(fact.lower() in chunks[c][2].lower()
                       for c in case["relevance"] if c in chunks):
                errors.append(f"{name}: a required fact is not in any gold chunk")
    if len({c.get("dataset_version") for c in cases}) != 1:
        errors.append("dataset: cases must share one dataset_version")
    return errors


def load(path=PATH):
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    errors = check(cases, corpus())
    if errors:
        raise ValueError("; ".join(errors))
    return cases
