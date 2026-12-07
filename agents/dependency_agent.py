"""Dependency Agent node."""
from __future__ import annotations

from typing import Any

from analyzers.python_ast import build_dependency_graph
from tools import log_audit


def dependency_agent_node(state: dict[str, Any]) -> dict[str, Any]:
    profile = state.get("repository_profile")
    if not profile:
        return {"errors": state.get("errors", []) + ["Repository profile missing."]}
    graph = build_dependency_graph(profile)
    log_audit("AGENT_DEPENDENCY_ANALYSIS", {
        "module_edges": graph["edge_count"],
        "symbol_count": len(graph["symbol_references"]),
    })
    return {"dependency_graph": graph, "status": "dependencies_analyzed"}
