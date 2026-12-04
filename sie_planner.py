import ast
import os
import numpy as np
from tools import sie

REPO_DIR = "./target_repo"

def get_sie_embedding(text: str) -> np.ndarray:
    res = sie.encode("BAAI/bge-m3", {"text": text[:1500]})
    vec = np.array(res["dense"], dtype=np.float32)
    return vec / (np.linalg.norm(vec) + 1e-9)

def extract_functions(filepath: str) -> list[dict]:
    full_path = os.path.join(REPO_DIR, filepath)
    with open(full_path, "r", encoding="utf-8") as f:
        source = f.read()

    tree = ast.parse(source)
    lines = source.splitlines()
    functions = []

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            func_code = "\n".join(lines[node.lineno - 1 : node.end_lineno])
            functions.append({
                "name": node.name,
                "start_line": node.lineno,
                "end_line": node.end_lineno,
                "loc": node.end_lineno - node.lineno + 1,
                "code": func_code
            })
    return functions

def sie_find_callers(func_name: str, func_code: str) -> list[str]:
    """Scans the entire target_repo for callers and ranks them via SIE bge-m3 embeddings."""
    candidates = []
    for root, dirs, files in os.walk(REPO_DIR):
        dirs[:] = [d for d in dirs if d not in (".git", "venv", "__pycache__", "tests", "test")]
        for file in files:
            if file.endswith(".py"):
                path = os.path.join(root, file)
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    for idx, line in enumerate(f, 1):
                        if f"{func_name}(" in line and f"def {func_name}" not in line:
                            rel_path = os.path.relpath(path, REPO_DIR)
                            candidates.append(f"{rel_path}:{idx} -> {line.strip()}")

    if not candidates:
        return []

    query_vec = get_sie_embedding(f"Function {func_name}:\n{func_code}")
    scored = []
    for c in candidates[:8]:
        c_vec = get_sie_embedding(c)
        score = float(np.dot(query_vec, c_vec))
        scored.append((score, c))

    scored.sort(reverse=True)
    return [c for _, c in scored[:3]]

def sie_rank_and_plan(filepath: str) -> list[dict]:
    """Enriches functions with SIE caller retrieval and sorts easiest -> hardest."""
    funcs = extract_functions(filepath)
    for fn in funcs:
        fn["callers"] = sie_find_callers(fn["name"], fn["code"])

    funcs.sort(key=lambda f: (len(f["callers"]), f["loc"]))
    return funcs
