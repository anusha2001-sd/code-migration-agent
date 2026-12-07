"""Shared typed state passed between LangGraph nodes."""
from __future__ import annotations

from typing import Any, TypedDict


class MigrationState(TypedDict, total=False):
    migration_id: str
    repo_path: str
    source_language: str
    source_version: str
    target_version: str
    requested_scope: list[str]

    repository_profile: dict[str, Any]
    dependency_graph: dict[str, Any]
    knowledge_query: str
    knowledge_evidence: list[dict[str, Any]]
    migration_plan: list[dict[str, Any]]

    errors: list[str]
    warnings: list[str]
    status: str
    next_action: str
    audit_events: list[dict[str, Any]]
