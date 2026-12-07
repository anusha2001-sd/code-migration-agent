"""Knowledge Agent: gathers local migration docs and ranks evidence with SIE."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from intelligence.sie_service import SIEIntelligence, lexical_rank
from knowledge.chunker import chunk_documents, load_knowledge_documents
from tools import log_audit


def _knowledge_paths(repo_root: Path) -> list[Path]:
    paths = []
    explicit = os.getenv("MIGRATION_KNOWLEDGE_PATHS", "")
    for value in explicit.split(os.pathsep):
        if value.strip():
            paths.append(Path(value.strip()))
    for candidate in [
        repo_root / "AGENTS.md",
        repo_root / "README.md",
        repo_root / "docs",
        Path("knowledge/corpus"),
    ]:
        if candidate.is_file():
            paths.append(candidate)
        elif candidate.is_dir():
            paths.extend(candidate.rglob("*.md"))
            paths.extend(candidate.rglob("*.txt"))
    unique = []
    seen = set()
    for path in paths:
        key = str(path.resolve())
        if key not in seen:
            unique.append(path)
            seen.add(key)
    return unique


def knowledge_agent_node(state: dict[str, Any]) -> dict[str, Any]:
    repo_root = Path(state["repo_path"]).resolve()
    profile = state.get("repository_profile", {})
    query = state.get("knowledge_query") or (
        f"Migration from {state.get('source_version', 'unknown')} to "
        f"{state.get('target_version', 'unspecified')} for Python. "
        "Compatibility changes, deprecated APIs, tests and safe migration patterns."
    )

    docs = load_knowledge_documents(_knowledge_paths(repo_root))
    chunks = chunk_documents(docs)
    if not chunks:
        log_audit("AGENT_KNOWLEDGE_EMPTY", {"repo": str(repo_root)})
        return {
            "knowledge_query": query,
            "knowledge_evidence": [],
            "warnings": state.get("warnings", []) + [
                "No local migration knowledge documents were found; add migration docs to knowledge/corpus."
            ],
        }

    service = SIEIntelligence()
    if service.available:
        ranked = service.rank(query, chunks)
    else:
        ranked = lexical_rank(query, chunks)

    evidence = [
        {
            "source": item["source"],
            "title": item["title"],
            "chunk_id": item["id"],
            "score": item["score"],
            "ranking_method": item["ranking_method"],
            "excerpt": item["text"][:1200],
        }
        for item in ranked[:8]
    ]
    log_audit("AGENT_KNOWLEDGE_RETRIEVAL", {
        "chunks": len(chunks), "returned": len(evidence),
        "method": evidence[0]["ranking_method"] if evidence else "none",
    })
    return {
        "knowledge_query": query,
        "knowledge_evidence": evidence,
        "status": "knowledge_retrieved",
    }
