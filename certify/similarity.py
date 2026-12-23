"""Rank requirements by how similar their wording is."""

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def similar_requirements(requirements: list[dict], req_id: str, top: int = 5) -> list[dict]:
    ids = [r["id"] for r in requirements]
    if req_id not in ids:
        raise ValueError(f"Requirement {req_id} does not exist")
    matrix = TfidfVectorizer(sublinear_tf=True, ngram_range=(1, 2)).fit_transform(
        [r["text"] for r in requirements]
    )
    position = ids.index(req_id)
    scores = cosine_similarity(matrix[position], matrix)[0]
    ranked = sorted(zip(scores, requirements), key=lambda pair: -pair[0])
    return [
        {"id": r["id"], "text": r["text"], "similarity": round(float(score), 3)}
        for score, r in ranked
        if r["id"] != req_id and score > 0
    ][:top]
