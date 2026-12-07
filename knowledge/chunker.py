"""Small deterministic document chunker with source metadata."""
from __future__ import annotations

from pathlib import Path
from typing import Any


SUPPORTED = {".md", ".txt", ".rst", ".py"}


def load_knowledge_documents(paths: list[str | Path]) -> list[dict[str, Any]]:
    documents = []
    for item in paths:
        path = Path(item)
        if not path.is_file() or path.suffix.lower() not in SUPPORTED:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        documents.append({
            "source": str(path.resolve()),
            "title": path.name,
            "text": text,
            "content_type": path.suffix.lower().lstrip("."),
        })
    return documents


def chunk_documents(
    documents: list[dict[str, Any]], chunk_size: int = 1200, overlap: int = 150
) -> list[dict[str, Any]]:
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Require chunk_size > overlap >= 0.")
    chunks = []
    for doc in documents:
        text = doc["text"]
        start = 0
        index = 0
        while start < len(text):
            end = min(len(text), start + chunk_size)
            chunks.append({
                "id": f'{doc["source"]}#chunk-{index}',
                "source": doc["source"],
                "title": doc["title"],
                "content_type": doc["content_type"],
                "chunk_index": index,
                "text": text[start:end],
            })
            if end == len(text):
                break
            start = end - overlap
            index += 1
    return chunks
