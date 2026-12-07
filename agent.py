"""CLI entry point for the M1/M2 multi-agent migration analysis workflow."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from orchestrator.graph import run_migration_analysis


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-agent code migration planner")
    parser.add_argument("--repo-dir", required=True, help="Path to a clean or read-only target repository")
    parser.add_argument("--target-version", required=True, help="Target runtime/framework version")
    parser.add_argument("--scope", action="append", default=[], help="Optional relative file/module scope; repeatable")
    parser.add_argument("--knowledge-query", default="", help="Optional focused migration knowledge query")
    parser.add_argument("--output", default="migration_plan.json")
    args = parser.parse_args()

    result = run_migration_analysis(
        repo_path=args.repo_dir,
        target_version=args.target_version,
        requested_scope=args.scope,
        knowledge_query=args.knowledge_query or None,
    )
    output = {
        "status": result.get("status"),
        "repository_profile": result.get("repository_profile"),
        "dependency_graph": result.get("dependency_graph"),
        "knowledge_evidence": result.get("knowledge_evidence", []),
        "migration_plan": result.get("migration_plan"),
        "warnings": result.get("warnings", []),
        "errors": result.get("errors", []),
    }
    Path(args.output).write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": output["status"],
        "python_files": output.get("repository_profile", {}).get("file_count", 0),
        "dependency_edges": output.get("dependency_graph", {}).get("edge_count", 0),
        "planned_units": output.get("migration_plan", {}).get("unit_count", 0),
        "knowledge_items": len(output["knowledge_evidence"]),
        "output": args.output,
    }, indent=2))
    return 0 if output["status"] == "planned" else 1


if __name__ == "__main__":
    raise SystemExit(main())
