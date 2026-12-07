from pathlib import Path

from sie_planner import build_dependency_index, extract_functions


def test_extracts_top_level_functions(tmp_path: Path):
    module = tmp_path / "sample.py"
    module.write_text(
        "def leaf(x):\n    return x\n\n"
        "def caller(x):\n    return leaf(x)\n",
        encoding="utf-8",
    )
    functions = extract_functions("sample.py", tmp_path)
    assert [item["name"] for item in functions] == ["leaf", "caller"]
    assert functions[0]["code"].startswith("def leaf")


def test_dependency_index_finds_static_references(tmp_path: Path):
    (tmp_path / "a.py").write_text(
        "def target():\n    return 1\n", encoding="utf-8"
    )
    (tmp_path / "b.py").write_text(
        "from a import target\n\n"
        "def run():\n    return target()\n", encoding="utf-8"
    )
    index = build_dependency_index(tmp_path)
    assert "b.py" in index["target"]
