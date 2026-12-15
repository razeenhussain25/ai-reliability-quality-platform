"""Release gate: no critical failure and nothing worse than the committed baseline.

There are deliberately no average-score thresholds; none have been agreed.
"""

CRITICAL = ("tenant_isolation", "grounded")  # must be 1.0 wherever scored
TOLERANCE = 1e-6


def critical_failures(results):
    return [f"critical: {case} {metric}"
            for case, scores in results.items() for metric in CRITICAL
            if scores[metric] is not None and scores[metric] < 1]


def evaluate(results, meta, baseline):
    """results: {case_id: {metric: score or None}}. Returns a list of reasons to block."""
    reasons = critical_failures(results)
    if baseline is None:
        return reasons + ["baseline: missing"]
    for key in ("dataset_version", "dataset_hash"):
        if baseline[key] != meta[key]:
            return reasons + [f"baseline: {key} differs; review, then update the baseline"]
    if set(baseline["scores"]) != set(results):
        return reasons + ["baseline: case list differs"]
    for case, scores in results.items():
        before = baseline["scores"][case]
        for metric, score in scores.items():
            old = before.get(metric)
            if score is None:
                continue
            # A newly applicable score below 1 is also a change for the worse.
            if score < (1 if old is None else old) - TOLERANCE:
                reasons.append(f"regression: {case} {metric} {old} -> {round(score, 4)}")
    return reasons
