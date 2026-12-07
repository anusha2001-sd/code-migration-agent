"""Thin SIE adapter reusing the repository's lazy SIE client.

The adapter intentionally uses the encode interface already present in the
uploaded project. It does not guess at undocumented rerank APIs.
"""
from __future__ import annotations

import os
from typing import Any

from tools import get_sie_client, log_audit


class SIEUnavailable(RuntimeError):
    pass


class SIEIntelligence:
    def __init__(self):
        self.client = get_sie_client()

    @property
    def available(self) -> bool:
        return self.client is not None

    def embed(self, text: str) -> list[float]:
        if not self.client:
            raise SIEUnavailable("SIE is not configured; set SIE_API_KEY.")
        model = os.getenv("SIE_EMBEDDING_MODEL", "BAAI/bge-m3")
        result = self.client.encode(model, {"text": text[:4000]})
        vector = result.get("dense") if isinstance(result, dict) else None
        if not vector:
            raise RuntimeError("SIE encode response did not contain a 'dense' vector.")
        return [float(value) for value in vector]

    def rank(self, query: str, documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Cosine-rank with SIE embeddings; deterministic lexical fallback is separate."""
        try:
            import numpy as np
            q = np.asarray(self.embed(query), dtype=np.float32)
            q_norm = np.linalg.norm(q) or 1.0
            scored = []
            for doc in documents:
                v = np.asarray(self.embed(doc["text"]), dtype=np.float32)
                v_norm = np.linalg.norm(v) or 1.0
                score = float(np.dot(q, v) / (q_norm * v_norm))
                scored.append({**doc, "score": score, "ranking_method": "sie_embedding_cosine"})
            return sorted(scored, key=lambda item: item["score"], reverse=True)
        except Exception as exc:
            log_audit("SIE_RANKING_FALLBACK", {"error": str(exc)})
            return lexical_rank(query, documents)


def lexical_rank(query: str, documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    terms = {token.lower() for token in query.split() if len(token) > 2}
    scored = []
    for doc in documents:
        content = doc["text"].lower()
        score = sum(1 for term in terms if term in content)
        scored.append({**doc, "score": float(score), "ranking_method": "lexical_fallback"})
    return sorted(scored, key=lambda item: item["score"], reverse=True)
