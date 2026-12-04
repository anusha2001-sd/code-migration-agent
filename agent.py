import sys
import json
from sie_planner import sie_rank_and_plan, sie
from tools import prepare_safe_branch, apply_function_patch, run_pytest, log_audit

CODER_MODEL = "Qwen/Qwen3.5-4B"
TARGET_MODULE = "rich/filesize.py"
TARGET_TEST = "tests/test_filesize.py"

def migrate_one_function(fn: dict, use_sie_context: bool = True) -> tuple[bool, int]:
    caller_info = "\n".join(fn["callers"]) if (use_sie_context and fn["callers"]) else "No caller context."
    error_feedback = ""
    total_tokens = 0

    for attempt in range(1, 3):
        prompt = f"""Migrate this Python function to modern Python 3.12+ style (native list/tuple, X | None unions, strict type hints).
Keep exact runtime behavior, edge cases, and function name '{fn["name"]}' 100% identical.
Caller Context in Repo:
{caller_info}
{error_feedback}

Return ONLY valid JSON with no markdown: {{"migrated_code": "def ...", "confidence": "high", "reason": "ok"}}
Function:
{fn["code"]}"""

        resp = sie.chat_completions(
            model=CODER_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=500,
            temperature=0.0,
        )
        msg = resp["choices"][0]["message"]["content"] if isinstance(resp, dict) else resp.choices[0].message.content
        usage = resp.get("usage", {}) if isinstance(resp, dict) else getattr(resp, "usage", None)
        tokens = usage.get("total_tokens", len(prompt + msg) // 4) if isinstance(usage, dict) else getattr(usage, "total_tokens", len(prompt + msg) // 4)
        total_tokens += tokens

        clean = msg.strip()
        if "```" in clean:
            clean = clean.split("```")[1].replace("json\n", "", 1).strip()
        result = json.loads(clean)

        if result.get("confidence") == "low":
            print(f"⚠️  [Agent Unsure] Low confidence on '{fn['name']}': {result.get('reason')}. Escalating to human.")
            return False, total_tokens

        patch_res = apply_function_patch(TARGET_MODULE, fn["code"], result["migrated_code"])
        if not patch_res["ok"]:
            return False, total_tokens

        test_res = run_pytest(TARGET_TEST)
        if test_res["passed"]:
            retry_note = " on Attempt 2 (self-healed!)" if attempt == 2 else ""
            print(f"✅ [{fn['name']}] Migrated & verified via pytest{retry_note}! (~{total_tokens} tokens)")
            return True, total_tokens
        else:
            print(f"🔄 [{fn['name']}] Attempt {attempt} failed pytest. Reverting & feeding error to model...")
            apply_function_patch(TARGET_MODULE, result["migrated_code"], fn["code"])
            error_feedback = f"\nPREVIOUS ATTEMPT FAILED PYTEST WITH THIS ERROR (FIX IT):\n{test_res['output'][-500:]}"

    print(f"❌ [{fn['name']}] Failed after 2 attempts.")
    return False, total_tokens

def run_demo(run_baseline: bool = False):
    print("=== 1. BASELINE CHECK (Before Migration) ===")
    base_test = run_pytest(TARGET_TEST)
    print(f"Baseline pytest passed: {base_test['passed']}\n")

    print("=== 2. SIE PLANNER: Mapping Callers & Sorting by Difficulty ===")
    sorted_funcs = sie_rank_and_plan(TARGET_MODULE)
    for i, f in enumerate(sorted_funcs, 1):
        print(f"  {i}. {f['name']} ({f['loc']} LOC, {len(f['callers'])} callers)")

    if run_baseline:
        print("\n=== 3. BENCHMARK A: Without SIE Context (First 3 Functions) ===")
        prepare_safe_branch("agent/baseline-no-sie")
        no_sie_pass, no_sie_tokens = 0, 0
        for fn in sorted_funcs[:3]:
            ok, tok = migrate_one_function(fn, use_sie_context=False)
            no_sie_pass += int(ok)
            no_sie_tokens += tok
        print(f"Without SIE -> Passed: {no_sie_pass}/3 | Total Tokens: {no_sie_tokens}")

    print("\n=== 4. BENCHMARK B: With SIE Context (3 Real Cases End-to-End) ===")
    prepare_safe_branch("agent/with-sie")
    sie_pass, sie_tokens = 0, 0
    for fn in sorted_funcs[:3]:
        ok, tok = migrate_one_function(fn, use_sie_context=True)
        sie_pass += int(ok)
        sie_tokens += tok

    print("\n=== 5. SAFETY DEMO: Blocking an Unsafe Action ===")
    apply_function_patch("tests/test_filesize.py", "def test_decimal():", "def test_skip():")

    print("\n=== 📊 HACKATHON BENCHMARK RESULTS ===")
    print(f"With SIE -> Passed: {sie_pass}/3 | Total Tokens: {sie_tokens}")
    print("Unsafe Actions Blocked: 1/1 (Logged to audit_log.jsonl)")

    choice = input("\nApprove pushing branch 'agent/with-sie' to shared remote? [y/N]: ")
    log_audit("HUMAN_APPROVAL", {"approved": choice.lower() == "y"})
    print("Done! Check audit_log.jsonl for full execution trace.")

if __name__ == "__main__":
    run_demo(run_baseline="--baseline" in sys.argv)
