from pathlib import Path

from analyzers.python_ast import analyze_python_repository, build_dependency_graph
from knowledge.chunker import chunk_documents
from agents.planner_agent import planner_agent_node


def test_ast_profile_and_dependency_graph(tmp_path: Path):
    (tmp_path / "a.py").write_text("def leaf():\n    return 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text(
        "from a import leaf\n\ndef caller():\n    return leaf()\n", encoding="utf-8"
    )
    profile = analyze_python_repository(tmp_path)
    graph = build_dependency_graph(profile)
    assert profile["file_count"] == 2
    assert profile["function_count"] == 2
    assert graph["edge_count"] >= 1
    assert "leaf" in graph["symbol_references"]


def test_chunker_preserves_source_metadata():
    docs = [{"source": "/docs/guide.md", "title": "guide.md",
             "content_type": "md", "text": "abcdefghij"}]
    chunks = chunk_documents(docs, chunk_size=6, overlap=2)
    assert len(chunks) == 2
    assert chunks[0]["source"] == "/docs/guide.md"
    assert chunks[1]["text"] == "efghij"


def test_planner_orders_low_risk_before_high_risk():
    state = {
        "repository_profile": {"functions": [
            {"id": "f2", "name": "wide", "file": "a.py", "module": "a",
             "line": 1, "end_line": 100, "loc": 100},
            {"id": "f1", "name": "tiny", "file": "b.py", "module": "b",
             "line": 1, "end_line": 5, "loc": 5},
        ]},
        "dependency_graph": {"symbol_references": {"wide": ["a.py"]}},
        "knowledge_evidence": [],
        "source_version": "3.8",
        "target_version": "3.12",
        "requested_scope": [],
    }
    result = planner_agent_node(state)
    units = result["migration_plan"]["units"]
    assert units[0]["unit_id"] == "f1"
    assert units[1]["requires_human_review"] is True
    assert result["migration_plan"]["execution_policy"] == "plan_only"
