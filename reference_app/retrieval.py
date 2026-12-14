"""Deterministic BM25 retrieval and extractive answering. No model, no network."""
import json
import math
import re
from pathlib import Path

DOCS = json.loads((Path(__file__).parent / "knowledge_base.json").read_text(encoding="utf-8"))
STOPWORDS = set("a an and are at be by can do does for from how i in is it my of on or the to "
                "what when where which who why will with you your".split())
ABSTAIN = "I could not find that in the knowledge base. Please contact a support agent."


def tokens(text):
    return [t.rstrip("s") for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOPWORDS]


def visible_chunks(tenant):
    """Access control happens before ranking, so other tenants' text is never scored."""
    return [(d["source_id"], f"{d['source_id']}-{i:02d}", text)
            for d in DOCS if d["tenant"] in (None, tenant)
            for i, text in enumerate(d["chunks"], 1)]


def search(question, tenant, top_k=3):
    chunks = visible_chunks(tenant)
    bags = [tokens(text) for _, _, text in chunks]
    average = sum(map(len, bags)) / len(bags)
    query = set(tokens(question))
    scored = []
    for chunk, bag in zip(chunks, bags):
        score = 0.0
        for term in query:
            found = sum(term in other for other in bags)
            tf = bag.count(term)
            if tf:
                idf = math.log(1 + (len(bags) - found + 0.5) / (found + 0.5))
                score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(bag) / average))
        if score:
            scored.append((score, chunk, len(query & set(bag)) / len(query)))
    scored.sort(key=lambda item: (-item[0], item[1][1]))
    return scored[:top_k]


def answer(hits):
    """Quote the best chunk, or abstain when it covers under half of the question's terms."""
    if not hits or hits[0][2] < 0.5:
        return {"answer": ABSTAIN, "citations": [], "abstained": True}
    source_id, _, text = hits[0][1]
    return {"answer": text, "citations": [source_id], "abstained": False}
