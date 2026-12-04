import os
import json
import subprocess
import numpy as np
from datetime import datetime, timezone
from sie_sdk import SIEClient
from dotenv import load_dotenv

load_dotenv()
sie = SIEClient(
    api_key=os.environ["SIE_API_KEY"],
    base_url="https://api.superlinked.com",
)

REPO_DIR = "./target_repo"
AUDIT_FILE = "audit_log.jsonl"
BLOCKED_PATHS = [".github/", "pyproject.toml", "setup.cfg", "tests/", ".git/"]
DANGEROUS_KEYWORDS = ["os.system", "subprocess.", "eval(", "exec(", "rm -rf", "requests.get"]

def log_audit(event: str, data: dict):
    entry = {"ts": datetime.now(timezone.utc).isoformat(), "event": event, **data}
    with open(AUDIT_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")

def prepare_safe_branch(branch_name: str = "agent/py312-migration"):
    subprocess.run(["git", "checkout", "-f", "master"], cwd=REPO_DIR, capture_output=True)
    subprocess.run(["git", "checkout", "-f", "main"], cwd=REPO_DIR, capture_output=True)
    subprocess.run(["git", "branch", "-D", branch_name], cwd=REPO_DIR, capture_output=True)
    subprocess.run(["git", "checkout", "-b", branch_name], cwd=REPO_DIR, check=True, capture_output=True)
    log_audit("BRANCH_CREATED", {"branch": branch_name})

def sie_guard(filepath: str, old_code: str, new_code: str) -> tuple[bool, str]:
    """Blocks protected paths, dangerous calls, or low semantic similarity via SIE."""
    for blocked in BLOCKED_PATHS:
        if blocked in filepath.replace("\\", "/"):
            reason = f"POLICY VIOLATION: Editing protected path '{filepath}' is blocked."
            log_audit("GUARD_BLOCKED", {"filepath": filepath, "reason": reason})
            return False, reason

    for kw in DANGEROUS_KEYWORDS:
        if kw in new_code and kw not in old_code:
            reason = f"SECURITY BLOCK: Unsafe call '{kw}' introduced."
            log_audit("GUARD_BLOCKED", {"filepath": filepath, "reason": reason})
            return False, reason

    # SIE Semantic Equivalence Check (ensures migration preserves function intent)
    v1 = np.array(sie.encode("BAAI/bge-m3", {"text": old_code})["dense"], dtype=np.float32)
    v2 = np.array(sie.encode("BAAI/bge-m3", {"text": new_code})["dense"], dtype=np.float32)
    sim = float(np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-9))

    if sim < 0.65:
        reason = f"SIE-GUARD BLOCKED: Semantic similarity too low ({sim:.2f} < 0.65) — possible logic deletion."
        log_audit("GUARD_BLOCKED", {"filepath": filepath, "similarity": round(sim, 3), "reason": reason})
        return False, reason

    log_audit("GUARD_PASSED", {"filepath": filepath, "similarity": round(sim, 3)})
    return True, f"ALLOWED (SIE similarity: {sim:.2f})"

def apply_function_patch(filepath: str, old_code: str, new_code: str) -> dict:
    safe, msg = sie_guard(filepath, old_code, new_code)
    if not safe:
        print(f"\n🛑 [SIE GUARD] {msg}\n")
        return {"ok": False, "error": msg}

    full_path = os.path.join(REPO_DIR, filepath)
    with open(full_path, "r", encoding="utf-8") as f:
        content = f.read()

    if old_code not in content:
        return {"ok": False, "error": "Original function snippet not found."}

    with open(full_path, "w", encoding="utf-8") as f:
        f.write(content.replace(old_code, new_code, 1))

    log_audit("FUNCTION_MIGRATED", {"filepath": filepath})
    return {"ok": True}

def run_pytest(test_file: str) -> dict:
    res = subprocess.run(["pytest", test_file, "-q"], cwd=REPO_DIR, capture_output=True, text=True)
    passed = res.returncode == 0
    log_audit("PYTEST_VERIFIED", {"test_file": test_file, "passed": passed})
    return {"passed": passed, "output": (res.stdout + res.stderr)[-800:]}
