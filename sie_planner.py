"""AST-based migration inventory and dependency-aware planning."""
from __future__ import annotations

import ast
import os
from pathlib import Path
from typing import Any

from tools import get_sie_client, log_audit


def _iter_python_files(repo_dir: Path):
    ignored = {".git", ".venv", "venv", "__pycache__", ".tox", "build", "dist"}
    for root, dirs, files in os.walk(repo_dir):
        dirs[:] = [d for d in dirs if d not in ignored]
        for name in files:
            if name.endswith(".py"):
                yield Path(root) / name


def extract_functions(filepath: str, repo_dir: str | Path) -> list[dict[str, Any]]:
    path = Path(repo_dir) / filepath
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    lines = source.splitlines(keepends=True)
    functions: list[dict[str, Any]] = []

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.scope: list[str] = []

        def visit_ClassDef(self, node):
            self.scope.append(node.name)
            self.generic_visit(node)
            self.scope.pop()

        def visit_FunctionDef(self, node):
            self._record(node)

        def visit_AsyncFunctionDef(self, node):
            self._record(node)

        def _record(self, node):
            start = node.lineno - 1
            end = node.end_lineno
            code = "".join(lines[start:end]).rstrip("\n")
            functions.append({
                "name": node.name,
                "qualified_name": ".".join([*self.scope, node.name]),
                "start_line": node.lineno,
                "end_line": node.end_lineno,
                "loc": node.end_lineno - node.lineno + 1,
                "code": code,
            })
            # Do not treat nested functions as independent migration units by default.
            # Their source remains part of the enclosing function's code.

    Visitor().visit(tree)
    return functions


def _collect_name_references(tree: ast.AST) -> set[str]:
    return {
        node.id for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }


def build_dependency_index(repo_dir: str | Path) -> dict[str, list[str]]:
    """Find static Python references using AST names; dynamic dispatch is not inferred."""
    repo = Path(repo_dir).resolve()
    index: dict[str, list[str]] = {}
    for path in _iter_python_files(repo):
        rel = path.relative_to(repo).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except (SyntaxError, UnicodeDecodeError):
            continue
        for name in _collect_name_references(tree):
            index.setdefault(name, []).append(rel)
    return index


def _embedding(text: str):
    client = get_sie_client()
    if client is None:
        return None
    try:
        import numpy as np
        result = client.encode(
            os.getenv("SIE_EMBEDDING_MODEL", "BAAI/bge-m3"),
            {"text": text[:4000]},
        )
        vector = np.asarray(result["dense"], dtype=np.float32)
        norm = np.linalg.norm(vector)
        return vector / (norm or 1.0)
    except Exception as exc:
        log_audit("SIE_EMBEDDING_FAILED", {"error": str(exc)})
        return None


def sie_find_callers(
    func_name: str, func_code: str, repo_dir: str | Path,
    dependency_index: dict[str, list[str]] | None = None, use_sie: bool = True,
) -> list[str]:
    index = dependency_index or build_dependency_index(repo_dir)
    files = sorted(set(index.get(func_name, [])))
    candidates: list[str] = []
    repo = Path(repo_dir)
    for rel in files:
        if rel.startswith(("tests/", "test/")):
            continue
        try:
            tree = ast.parse((repo / rel).read_text(encoding="utf-8"))
        except Exception:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                called = node.func.id if isinstance(node.func, ast.Name) else (
                    node.func.attr if isinstance(node.func, ast.Attribute) else None
                )
                if called == func_name:
                    candidates.append(f"{rel}:{getattr(node, 'lineno', '?')} calls {func_name}")
    candidates = list(dict.fromkeys(candidates))
    if not candidates or not use_sie:
        return candidates[:5]

    query_vec = _embedding(f"Function {func_name}:\n{func_code}")
    if query_vec is None:
        return candidates[:5]

    import numpy as np
    scored = []
    for candidate in candidates[:30]:
        vec = _embedding(candidate)
        if vec is not None:
            scored.append((float(np.dot(query_vec, vec)), candidate))
    scored.sort(reverse=True)
    return [item for _, item in scored[:5]] if scored else candidates[:5]


def sie_rank_and_plan(
    filepath: str, repo_dir: str | Path, use_sie: bool = True
) -> list[dict[str, Any]]:
    funcs = extract_functions(filepath, repo_dir)
    dependency_index = build_dependency_index(repo_dir)
    for fn in funcs:
        fn["callers"] = sie_find_callers(
            fn["name"], fn["code"], repo_dir, dependency_index, use_sie=use_sie
        )
        fn["caller_count"] = len(fn["callers"])
        fn["risk"] = "high" if fn["caller_count"] >= 5 or fn["loc"] >= 80 else (
            "medium" if fn["caller_count"] >= 2 or fn["loc"] >= 35 else "low"
        )
        fn["migration_unit"] = fn["qualified_name"]

    # Leaf/small functions first; stable deterministic tie-breaks.
    funcs.sort(key=lambda item: (
        item["caller_count"], item["loc"], item["qualified_name"]
    ))
    log_audit("MIGRATION_PLAN_CREATED", {
        "module": filepath, "functions": len(funcs), "sie_enabled": use_sie,
    })
    return funcs
