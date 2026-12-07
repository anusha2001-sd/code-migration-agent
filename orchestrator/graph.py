"""LangGraph orchestration for M1/M2: analyze, map, retrieve, plan."""
from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from agents.repository_analyst import repository_analyst_node
from agents.dependency_agent import dependency_agent_node
from agents.knowledge_agent import knowledge_agent_node
from agents.planner_agent import planner_agent_node
from orchestrator.state import MigrationState
from tools import log_audit


def _route_after_analysis(state: MigrationState) -> str:
    return "stop" if state.get("errors") else "continue"


def build_migration_graph():
    graph = StateGraph(MigrationState)
    graph.add_node("repository_analyst", repository_analyst_node)
    graph.add_node("dependency_agent", dependency_agent_node)
    graph.add_node("knowledge_agent", knowledge_agent_node)
    graph.add_node("planner_agent", planner_agent_node)

    graph.add_edge(START, "repository_analyst")
    graph.add_conditional_edges(
        "repository_analyst",
        _route_after_analysis,
        {"continue": "dependency_agent", "stop": END},
    )
    graph.add_edge("dependency_agent", "knowledge_agent")
    graph.add_edge("knowledge_agent", "planner_agent")
    graph.add_edge("planner_agent", END)
    return graph.compile()


def run_migration_analysis(
    repo_path: str,
    target_version: str,
    requested_scope: list[str] | None = None,
    knowledge_query: str | None = None,
) -> dict[str, Any]:
    initial: MigrationState = {
        "migration_id": "analysis-run",
        "repo_path": repo_path,
        "target_version": target_version,
        "requested_scope": requested_scope or [],
        "knowledge_query": knowledge_query or "",
        "status": "started",
        "errors": [],
        "warnings": [],
    }
    log_audit("ORCHESTRATOR_STARTED", {
        "repo_path": repo_path, "target_version": target_version,
    })
    result = build_migration_graph().invoke(initial)
    log_audit("ORCHESTRATOR_FINISHED", {
        "status": result.get("status"),
        "planned_units": result.get("migration_plan", {}).get("unit_count", 0),
    })
    return result
