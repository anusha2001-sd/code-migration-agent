"""Repository Analyst agent node."""
from __future__ import annotations

import configparser
import re
from pathlib import Path
from typing import Any

from analyzers.python_ast import analyze_python_repository
from tools import log_audit


def _read_text(path: Path, limit: int = 30000) -> str:
    try:
        return path.read_text(encoding="utf-8")[:limit]
    except (OSError, UnicodeDecodeError):
        return ""


def _detect_python_version(root: Path) -> tuple[str, str]:
    pyproject = root / "pyproject.toml"
    text = _read_text(pyproject)
    patterns = [
        r'requires-python\s*=\s*["\']([^"\']+)["\']',
        r'python\s*=\s*["\']([^"\']+)["\']',
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1), "pyproject.toml"

    setup_cfg = root / "setup.cfg"
    parser = configparser.ConfigParser()
    try:
        parser.read(setup_cfg)
        if parser.has_option("options", "python_requires"):
            return parser.get("options", "python_requires"), "setup.cfg"
    except configparser.Error:
        pass

    return "unknown", "not_declared"


def repository_analyst_node(state: dict[str, Any]) -> dict[str, Any]:
    root = Path(state["repo_path"]).resolve()
    if not root.is_dir():
        return {
            "status": "failed",
            "errors": [f"Repository directory does not exist: {root}"],
        }

    profile = analyze_python_repository(root)
    version, version_source = _detect_python_version(root)
    readme = _read_text(root / "README.md", 6000)
    profile.update({
        "source_version": version,
        "version_source": version_source,
        "readme_excerpt": readme,
        "detected_frameworks": [],
    })

    dependency_files = [
        name for name in (
            "pyproject.toml", "requirements.txt", "requirements-dev.txt",
            "setup.py", "setup.cfg", "Pipfile", "poetry.lock",
        ) if (root / name).exists()
    ]
    profile["dependency_manifests"] = dependency_files

    warnings = list(state.get("warnings", []))
    if version == "unknown":
        warnings.append("Python version constraint was not detected; planner must not assume a source version.")
    if profile["syntax_errors"]:
        warnings.append(f"{len(profile['syntax_errors'])} Python files could not be parsed.")
    log_audit("AGENT_REPOSITORY_ANALYSIS", {
        "repo": str(root), "python_files": profile["file_count"],
        "functions": profile["function_count"],
    })
    return {
        "repository_profile": profile,
        "source_language": "python",
        "source_version": version,
        "warnings": warnings,
        "status": "analyzed",
    }
