
import os
import json
import subprocess
import numpy as np

from datetime import datetime, timezone
from functools import lru_cache
from dotenv import load_dotenv

load_dotenv()

REPO_DIR = os.getenv("REPO_DIR", "./target_repo")
AUDIT_FILE = os.getenv("AUDIT_FILE", "audit_log.jsonl")

BLOCKED_PATHS = [
    ".github/",
    "pyproject.toml",
    "setup.cfg",
    "tests/",
    ".git/",
]

DANGEROUS_KEYWORDS = [
    "os.system",
    "subprocess.",
    "eval(",
    "exec(",
    "rm -rf",
    "requests.get",
]


def log_audit(event: str, data: dict):
    """Write structured audit events to JSONL."""
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        **data,
    }

    with open(AUDIT_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


@lru_cache(maxsize=1)
def get_sie_client():
    """
    Initialize SIE only when first requested.

    Returns None when SIE_API_KEY is not configured.
    The cached client is reused by all agents.
    """
    api_key = os.getenv("SIE_API_KEY")

    if not api_key:
        return None

    try:
        # Lazy import: lexical retrieval can still work without sie_sdk.
        from sie_sdk import SIEClient

        client = SIEClient(
            api_key=api_key,
            base_url=os.getenv(
                "SIE_BASE_URL",
                "https://api.superlinked.com",
            ),
        )

        return client

    except Exception as exc:
        log_audit(
            "SIE_INITIALIZATION_FAILED",
            {"error": str(exc)},
        )
        return None


def prepare_safe_branch(
    branch_name: str = "agent/py312-migration",
):
    """Create a dedicated migration branch."""
    subprocess.run(
        ["git", "checkout", "-f", "master"],
        cwd=REPO_DIR,
        capture_output=True,
    )

    subprocess.run(
        ["git", "checkout", "-f", "main"],
        cwd=REPO_DIR,
        capture_output=True,
    )

    subprocess.run(
        ["git", "branch", "-D", branch_name],
        cwd=REPO_DIR,
        capture_output=True,
    )

    subprocess.run(
        ["git", "checkout", "-b", branch_name],
        cwd=REPO_DIR,
        check=True,
        capture_output=True,
    )

    log_audit(
        "BRANCH_CREATED",
        {"branch": branch_name},
    )


def sie_guard(
    filepath: str,
    old_code: str,
    new_code: str,
) -> tuple[bool, str]:
    """
    Blocks protected paths, dangerous calls, or low semantic similarity.

    Fails closed if SIE is unavailable.
    """

    normalized_path = filepath.replace("\\", "/")

    for blocked in BLOCKED_PATHS:
        if (
            normalized_path == blocked.rstrip("/")
            or normalized_path.startswith(blocked)
        ):
            reason = (
                f"POLICY VIOLATION: Editing protected "
                f"path '{filepath}' is blocked."
            )

            log_audit(
                "GUARD_BLOCKED",
                {"filepath": filepath, "reason": reason},
            )

            return False, reason

    for keyword in DANGEROUS_KEYWORDS:
        if keyword in new_code and keyword not in old_code:
            reason = (
                f"SECURITY BLOCK: Unsafe call "
                f"'{keyword}' introduced."
            )

            log_audit(
                "GUARD_BLOCKED",
                {"filepath": filepath, "reason": reason},
            )

            return False, reason

    client = get_sie_client()

    if client is None:
        reason = (
            "SIE GUARD BLOCKED: SIE client is unavailable. "
            "Configure SIE_API_KEY before applying migrations."
        )

        log_audit(
            "GUARD_BLOCKED",
            {"filepath": filepath, "reason": reason},
        )

        return False, reason

    try:
        model = os.getenv(
            "SIE_EMBEDDING_MODEL",
            "BAAI/bge-m3",
        )

        v1 = np.asarray(
            client.encode(model, {"text": old_code})["dense"],
            dtype=np.float32,
        )

        v2 = np.asarray(
            client.encode(model, {"text": new_code})["dense"],
            dtype=np.float32,
        )

        norm1 = np.linalg.norm(v1)
        norm2 = np.linalg.norm(v2)

        if norm1 == 0 or norm2 == 0:
            raise ValueError("SIE returned a zero-length embedding.")

        similarity = float(
            np.dot(v1, v2) / (norm1 * norm2)
        )

        if similarity < 0.65:
            reason = (
                "SIE-GUARD BLOCKED: Semantic similarity too low "
                f"({similarity:.2f} < 0.65)."
            )

            log_audit(
                "GUARD_BLOCKED",
                {
                    "filepath": filepath,
                    "similarity": round(similarity, 3),
                    "reason": reason,
                },
            )

            return False, reason

        log_audit(
            "GUARD_PASSED",
            {
                "filepath": filepath,
                "similarity": round(similarity, 3),
            },
        )

        return True, f"ALLOWED (SIE similarity: {similarity:.2f})"

    except Exception as exc:
        reason = f"SIE GUARD ERROR: {exc}"

        log_audit(
            "GUARD_BLOCKED",
            {"filepath": filepath, "reason": reason},
        )

        return False, reason


def apply_function_patch(
    filepath: str,
    old_code: str,
    new_code: str,
) -> dict:
    """Apply a function patch after safety validation."""

    safe, message = sie_guard(
        filepath,
        old_code,
        new_code,
    )

    if not safe:
        print(f"\n[SIE GUARD] {message}\n")
        return {"ok": False, "error": message}

    full_path = os.path.join(REPO_DIR, filepath)

    with open(full_path, "r", encoding="utf-8") as f:
        content = f.read()

    if old_code not in content:
        return {
            "ok": False,
            "error": "Original function snippet not found.",
        }

    updated_content = content.replace(
        old_code,
        new_code,
        1,
    )

    with open(full_path, "w", encoding="utf-8") as f:
        f.write(updated_content)

    log_audit(
        "FUNCTION_MIGRATED",
        {"filepath": filepath},
    )

    return {"ok": True}


def run_pytest(test_file: str) -> dict:
    """Run pytest and record the result."""

    result = subprocess.run(
        ["pytest", test_file, "-q"],
        cwd=REPO_DIR,
        capture_output=True,
        text=True,
    )

    passed = result.returncode == 0

    log_audit(
        "PYTEST_VERIFIED",
        {
            "test_file": test_file,
            "passed": passed,
        },
    )

    return {
        "passed": passed,
        "output": (result.stdout + result.stderr)[-800:],
    }
