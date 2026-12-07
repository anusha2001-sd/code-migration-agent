"""Static Python analysis. Dynamic dispatch and reflection are reported as limits."""
from __future__ import annotations

import ast
import os
from pathlib import Path
from typing import Any

IGNORED_DIRS = {
    ".git", ".venv", "venv", "__pycache__", ".tox", "build", "dist",
    "node_modules", ".mypy_cache", ".pytest_cache",
}


def iter_python_files(repo_path: str | Path):
    root = Path(repo_path).resolve()
    for current, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        for name in files:
            if name.endswith(".py"):
                yield Path(current) / name


def module_name(path: Path, root: Path) -> str:
    rel = path.relative_to(root).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def analyze_python_repository(repo_path: str | Path) -> dict[str, Any]:
    root = Path(repo_path).resolve()
    files, functions, imports, calls = [], [], [], []
    syntax_errors = []

    for path in iter_python_files(root):
        rel = path.relative_to(root).as_posix()
        files.append(rel)
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel)
        except (SyntaxError, UnicodeDecodeError) as exc:
            syntax_errors.append({"file": rel, "error": str(exc)})
            continue

        mod = module_name(path, root)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append({
                    "id": f"{mod}:{node.name}:{node.lineno}",
                    "name": node.name,
                    "module": mod,
                    "file": rel,
                    "line": node.lineno,
                    "end_line": node.end_lineno,
                    "loc": node.end_lineno - node.lineno + 1,
                    "async": isinstance(node, ast.AsyncFunctionDef),
                })
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append({"source": mod, "target": alias.name, "file": rel, "kind": "import"})
            elif isinstance(node, ast.ImportFrom):
                imports.append({
                    "source": mod, "target": node.module or "",
                    "file": rel, "kind": "from_import",
                })
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    target = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    target = node.func.attr
                else:
                    target = "<dynamic>"
                calls.append({"source": mod, "target": target, "file": rel, "line": node.lineno})

    return {
        "root": str(root),
        "language": "python",
        "python_files": sorted(files),
        "file_count": len(files),
        "function_count": len(functions),
        "functions": functions,
        "imports": imports,
        "calls": calls,
        "syntax_errors": syntax_errors,
        "analysis_limits": [
            "Static AST analysis cannot fully resolve reflection, dynamic imports, monkey-patching, "
            "dependency injection, decorators that replace callables, or runtime plugin dispatch."
        ],
    }


def build_dependency_graph(profile: dict[str, Any]) -> dict[str, Any]:
    """Build module import edges and conservative symbol-to-file caller references."""
    module_edges = []
    known_modules = {
        item[:-3].replace("/", ".").replace("\\\\", ".")
        for item in profile.get("python_files", [])
        if item.endswith(".py")
    }
    for item in profile.get("imports", []):
        target = item["target"]
        if target and any(target == mod or target.startswith(mod + ".") for mod in known_modules):
            module_edges.append({
                "from": item["source"], "to": target,
                "file": item["file"], "kind": item["kind"],
            })

    symbol_files: dict[str, set[str]] = {}
    for call in profile.get("calls", []):
        if call["target"] != "<dynamic>":
            symbol_files.setdefault(call["target"], set()).add(call["file"])

    return {
        "module_edges": module_edges,
        "symbol_references": {
            name: sorted(paths) for name, paths in symbol_files.items()
        },
        "edge_count": len(module_edges),
        "analysis_mode": "static_ast",
    }
