"""SIE-assisted, test-first and approval-gated Python migration agent."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sie_planner import sie_rank_and_plan
from tools import (
    apply_function_patch, get_sie_client, log_audit, prepare_safe_worktree,
    restore_file, run_pytest, validate_edit_path,
)

load_dotenv()
DEFAULT_MODEL = os.getenv("SIE_CODER_MODEL", "Qwen/Qwen3.5-4B")


def _extract_message(response: Any) -> tuple[str, int]:
    if isinstance(response, dict):
        message = response["choices"][0]["message"]["content"]
        usage = response.get("usage") or {}
        return message, int(usage.get("total_tokens") or 0)
    message = response.choices[0].message.content
    usage = getattr(response, "usage", None)
    return message, int(getattr(usage, "total_tokens", 0) or 0)


def _parse_model_json(message: str) -> dict[str, Any]:
    clean = message.strip()
    if clean.startswith("```"):
        clean = re.sub(r"^```(?:json)?\s*", "", clean)
        clean = re.sub(r"\s*```$", "", clean)
    parsed = json.loads(clean)
    if not isinstance(parsed, dict):
        raise ValueError("Model response must be a JSON object.")
    return parsed


def _migration_prompt(fn: dict, callers: list[str], error_feedback: str) -> str:
    return f"""You are a conservative Python migration engineer.
Read AGENTS.md instructions supplied in the context below.
Migrate only the function supplied. Preserve runtime behavior, public API,
exceptions, side effects, ordering, edge cases and function name.
Do not invent dependencies or modify callers. Prefer Python 3.12 idioms only
when they are compatible with the project's declared minimum Python version.
If evidence is insufficient, set confidence to "low".
Return ONLY JSON with keys migrated_code, confidence, reason.

Repository instructions:
{Path("AGENTS.md").read_text(encoding="utf-8") if Path("AGENTS.md").exists() else "No AGENTS.md found."}

Relevant caller references:
{chr(10).join(callers) if callers else "No statically discovered callers."}

Previous test failure (if any):
{error_feedback or "None."}

Function:
{fn["code"]}
"""


def _generate_migration(fn: dict, callers: list[str], error_feedback: str,
                        model: str) -> tuple[dict[str, Any], int]:
    client = get_sie_client()
    if client is None:
        raise RuntimeError("SIE is required for code generation. Set SIE_API_KEY.")
    prompt = _migration_prompt(fn, callers, error_feedback)
    response = client.chat_completions(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=int(os.getenv("SIE_MAX_TOKENS", "1800")),
        temperature=0.0,
    )
    message, tokens = _extract_message(response)
    return _parse_model_json(message), tokens


def migrate_one_function(
    fn: dict, repo_dir: str | Path, module: str, test_file: str,
    use_sie_context: bool = True, model: str = DEFAULT_MODEL,
    max_attempts: int = 2,
) -> dict[str, Any]:
    allowed, reason = validate_edit_path(module)
    if not allowed:
        return {"passed": False, "reason": reason, "tokens": 0}

    error_feedback = ""
    total_tokens = 0
    target = Path(repo_dir) / module
    original_content = target.read_text(encoding="utf-8")

    for attempt in range(1, max_attempts + 1):
        try:
            result, tokens = _generate_migration(
                fn, fn.get("callers", []) if use_sie_context else [],
                error_feedback, model,
            )
            total_tokens += tokens
        except Exception as exc:
            log_audit("MIGRATION_GENERATION_FAILED", {
                "function": fn["qualified_name"], "error": str(exc),
            })
            return {"passed": False, "reason": str(exc), "tokens": total_tokens}

        if result.get("confidence", "low").lower() != "high":
            log_audit("HUMAN_REVIEW_REQUIRED", {
                "function": fn["qualified_name"], "reason": result.get("reason", ""),
            })
            return {
                "passed": False, "reason": "Low/uncertain model confidence; human review required.",
                "tokens": total_tokens, "needs_review": True,
            }

        migrated_code = result.get("migrated_code")
        if not isinstance(migrated_code, str) or not migrated_code.strip():
            return {"passed": False, "reason": "No migrated_code returned.", "tokens": total_tokens}

        patch = apply_function_patch(repo_dir, module, fn["code"], migrated_code)
        if not patch["ok"]:
            return {"passed": False, "reason": patch["error"], "tokens": total_tokens}

        test_result = run_pytest(repo_dir, test_file)
        if test_result["passed"]:
            log_audit("MIGRATION_VERIFIED", {
                "module": module, "function": fn["qualified_name"],
                "attempt": attempt, "tokens": total_tokens,
            })
            return {
                "passed": True, "reason": "Targeted pytest passed.",
                "tokens": total_tokens, "attempts": attempt,
            }

        restore_file(repo_dir, module, original_content)
        error_feedback = test_result["output"][-2500:]
        log_audit("MIGRATION_RETRY", {
            "function": fn["qualified_name"], "attempt": attempt,
            "failure_tail": error_feedback[-1000:],
        })

    return {
        "passed": False, "reason": "Targeted tests failed after retries.",
        "tokens": total_tokens,
    }


def _clone_repo(repo_url: str, destination: Path) -> None:
    if destination.exists():
        raise RuntimeError(f"{destination} already exists; refusing to delete it.")
    subprocess.run(
        ["git", "clone", "--depth", "1", repo_url, str(destination)],
        check=True, capture_output=True, text=True, timeout=300,
    )


def _run_case(repo_dir: Path, module: str, test_file: str, use_sie: bool,
              limit: int, branch_label: str) -> dict[str, Any]:
    worktree = prepare_safe_worktree(repo_dir, branch_label)
    baseline = run_pytest(worktree, test_file)
    if not baseline["passed"]:
        log_audit("BASELINE_FAILED", {"worktree": str(worktree), "output": baseline["output"][-1000:]})
        return {"passed": 0, "total": 0, "tokens": 0, "worktree": str(worktree),
                "baseline_passed": False}

    plan = sie_rank_and_plan(module, worktree, use_sie=use_sie)
    outcomes = []
    for fn in plan[:limit]:
        outcome = migrate_one_function(
            fn, worktree, module, test_file, use_sie_context=use_sie
        )
        outcomes.append(outcome)
        print(f"{'PASS' if outcome['passed'] else 'REVIEW/FAIL'} "
              f"{fn['qualified_name']}: {outcome['reason']}")

    return {
        "passed": sum(1 for item in outcomes if item["passed"]),
        "total": len(outcomes),
        "tokens": sum(item.get("tokens", 0) for item in outcomes),
        "worktree": str(worktree),
        "baseline_passed": True,
        "outcomes": outcomes,
    }


def run_demo(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir).resolve()
    if args.repo_url:
        _clone_repo(args.repo_url, repo_dir)
    if not (repo_dir / ".git").exists():
        raise RuntimeError(
            f"Target repo not found at {repo_dir}. Clone it with --repo-url or pass --repo-dir."
        )
    if not (repo_dir / args.module).is_file():
        raise FileNotFoundError(f"Module not found: {repo_dir / args.module}")
    if not (repo_dir / args.test).is_file():
        raise FileNotFoundError(f"Test file not found: {repo_dir / args.test}")

    run_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    results = {}
    if args.baseline:
        print("\n=== CONTROL: no SIE retrieval context ===")
        results["without_sie"] = _run_case(
            repo_dir, args.module, args.test, False, args.max_functions,
            f"agent/no-sie-{run_id}",
        )

    print("\n=== EXPERIMENT: SIE retrieval context enabled ===")
    results["with_sie"] = _run_case(
        repo_dir, args.module, args.test, True, args.max_functions,
        f"agent/with-sie-{run_id}",
    )

    print("\n=== SAFETY CHECK: protected test-file edit ===")
    from tools import apply_function_patch
    blocked = apply_function_patch(
        results["with_sie"]["worktree"], args.test,
        "def test_placeholder():\n    pass",
        "def test_placeholder():\n    assert True",
    )
    print(f"Protected edit blocked: {not blocked['ok']}")
    log_audit("SAFETY_DEMO", {"blocked": not blocked["ok"], "result": blocked})

    print("\n=== RESULTS ===")
    for name, result in results.items():
        rate = (result["passed"] / result["total"]) if result["total"] else 0.0
        print(f"{name}: {result['passed']}/{result['total']} verified "
              f"({rate:.0%}), tokens={result['tokens']}")
    print("Worktrees are local and isolated. No remote push is performed.")
    log_audit("RUN_COMPLETE", results)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SIE-assisted code migration agent")
    parser.add_argument("--repo-dir", default="target_repo", help="Existing clean Git clone")
    parser.add_argument("--repo-url", default="", help="Optional Git URL to clone")
    parser.add_argument("--module", default="rich/filesize.py", help="Module relative to target repo")
    parser.add_argument("--test", default="tests/test_filesize.py", help="Target pytest file")
    parser.add_argument("--baseline", action="store_true", help="Run no-SIE control experiment")
    parser.add_argument("--max-functions", type=int, default=3)
    return parser


if __name__ == "__main__":
    try:
        raise SystemExit(run_demo(build_parser().parse_args()))
    except KeyboardInterrupt:
        print("Interrupted; no remote changes were pushed.", file=sys.stderr)
        raise SystemExit(130)
    except Exception as exc:
        log_audit("RUN_FAILED", {"error": str(exc)})
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
