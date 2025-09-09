from typing import List, Dict, Tuple
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np


def _join_text(items: List[str]) -> str:
    return "\n".join(items)


def compute_match(candidate_text_ru: str, requirements_ru: List[str]) -> Tuple[float, List[str], List[str]]:
    """
    Compute cosine similarity between candidate consolidated text and vacancy requirements.
    Returns: (score_percent, matched_items, gaps)
    """
    req_text = _join_text(requirements_ru)
    corpus = [candidate_text_ru, req_text]
    vect = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
    tfidf = vect.fit_transform(corpus)
    sim = cosine_similarity(tfidf[0:1], tfidf[1:2])[0][0]

    score = float(np.clip(sim, 0.0, 1.0) * 100.0)

    # Simple keyword hit analysis
    matched = []
    gaps = []
    cand_lower = candidate_text_ru.lower()
    for req in requirements_ru:
        tokens = [t.strip() for t in req.lower().replace(",", " ").split()] if req else []
        hit = any(tok in cand_lower for tok in tokens if len(tok) > 2)
        if hit:
            matched.append(req)
        else:
            gaps.append(req)

    return round(score, 2), matched, gaps
