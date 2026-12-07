"""Migration Planner: creates ordered, evidence-linked migration units."""
from __future__ import annotations

from typing import Any

from tools import log_audit


def planner_agent_node(state: dict[str, Any]) -> dict[str, Any]:
    profile = state.get("repository_profile", {})
    graph = state.get("dependency_graph", {})
    evidence = state.get("knowledge_evidence", [])
    requested_scope = set(state.get("requested_scope", []))

    refs = graph.get("symbol_references", {})
    units = []
    for fn in profile.get("functions", []):
        if requested_scope and fn["file"] not in requested_scope and fn["module"] not in requested_scope:
            continue
        caller_files = refs.get(fn["name"], [])
        caller_count = len([f for f in caller_files if f != fn["file"]])
        loc = fn["loc"]
        risk = "high" if caller_count >= 5 or loc >= 80 else (
            "medium" if caller_count >= 2 or loc >= 35 else "low"
        )
        units.append({
            "unit_id": fn["id"],
            "name": fn["name"],
            "file": fn["file"],
            "module": fn["module"],
            "start_line": fn["line"],
            "end_line": fn["end_line"],
            "loc": loc,
            "caller_files": caller_files,
            "caller_count": caller_count,
            "risk": risk,
            "priority": 1 if risk == "low" else 2 if risk == "medium" else 3,
            "evidence": [
                {
                    "source": item["source"],
                    "chunk_id": item["chunk_id"],
                    "ranking_method": item["ranking_method"],
                    "score": item["score"],
                }
                for item in evidence[:3]
            ],
            "status": "planned",
            "requires_human_review": risk == "high",
        })

    units.sort(key=lambda item: (
        item["priority"], item["caller_count"], item["loc"], item["file"], item["start_line"]
    ))
    plan = {
        "source_version": state.get("source_version", "unknown"),
        "target_version": state.get("target_version", "unspecified"),
        "unit_count": len(units),
        "units": units,
        "execution_policy": "plan_only",
        "notes": [
            "No code has been modified by M1/M2.",
            "Static dependency analysis may miss dynamic dispatch and runtime relationships.",
            "High-risk units require human review before implementation.",
        ],
    }
    log_audit("AGENT_MIGRATION_PLAN", {
        "units": len(units),
        "high_risk": sum(1 for unit in units if unit["risk"] == "high"),
    })
    return {"migration_plan": plan, "status": "planned", "next_action": "human_review_or_m3"}
