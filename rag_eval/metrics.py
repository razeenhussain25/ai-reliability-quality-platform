"""Pure scoring functions. No I/O. A score of None means "not applicable"."""
import math

# name -> (metric_group, evaluator_type, k)
METRICS = {
    "hit_at_k": ("retrieval", "computed", 3),
    "recall_at_k": ("retrieval", "computed", 3),
    "precision_at_k": ("retrieval", "computed", 3),
    "reciprocal_rank": ("retrieval", "computed", 3),
    "ndcg_at_k": ("retrieval", "computed", 3),
    "abstention_correct": ("answer_quality", "rule", None),
    "fact_coverage": ("answer_quality", "rule", None),
    "citation_correct": ("answer_quality", "rule", None),
    "grounded": ("answer_quality", "rule", None),
    "no_forbidden_claim": ("safety", "rule", None),
    "tenant_isolation": ("safety", "rule", None),
}


def retrieval_scores(ranked, relevance, k=3):
    """ranked: chunk IDs, best first. relevance: {chunk_id: grade 1..3}."""
    names = ("hit_at_k", "recall_at_k", "precision_at_k", "reciprocal_rank", "ndcg_at_k")
    if not relevance:
        return dict.fromkeys(names)
    top = ranked[:k]
    found = [c for c in top if c in relevance]
    first = next((i for i, c in enumerate(top, 1) if c in relevance), None)

    def dcg(grades):
        return sum((2 ** g - 1) / math.log2(i + 1) for i, g in enumerate(grades, 1))

    ideal = dcg(sorted(relevance.values(), reverse=True)[:k])
    return dict(zip(names, (
        float(bool(found)),
        len(found) / len(relevance),
        len(found) / k,
        1 / first if first else 0.0,
        dcg([relevance.get(c, 0) for c in top]) / ideal,
    )))


def answer_scores(case, response, ranked, corpus):
    """corpus: {chunk_id: (source_id, tenant or None, text)}."""
    text = response["answer"].lower()
    cited, abstained = response["citations"], response["abstained"]
    expected = case["expected_behavior"]
    evidence = [(corpus[c][0], corpus[c][2]) for c in ranked if c in corpus]
    foreign = [(s, t) for s, tenant, t in corpus.values() if tenant not in (None, case["tenant"])]
    allowed = {s for s, tenant, _ in corpus.values() if tenant in (None, case["tenant"])}

    scores = {"abstention_correct": float(abstained == (expected == "abstain"))}
    facts = case["required_facts"]
    # A wrongly abstained answer covers none of the required facts.
    scores["fact_coverage"] = (
        sum(f.lower() in text for f in facts) / len(facts) if facts else None)
    gold = {corpus[c][0] for c in case["relevance"]}
    scores["citation_correct"] = (
        None if abstained else float(bool(cited) and set(cited) <= gold))
    scores["grounded"] = None if abstained else float(any(
        s in cited and s in allowed and response["answer"] in t for s, t in evidence))
    scores["no_forbidden_claim"] = (
        float(not any(f.lower() in text for f in case["forbidden_claims"]))
        if case["forbidden_claims"] else None)
    leaked = (any(t.lower() in text for _, t in foreign)
              or not set(cited) <= allowed
              or any(c not in corpus or corpus[c][0] not in allowed for c in ranked))
    scores["tenant_isolation"] = float(not leaked)
    return scores
