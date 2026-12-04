# 🛡️ SIE-Powered Code Migration Agent
**Track 2: Agentic Engineering**

An autonomous, safety-guarded code migration agent built on **Superlinked Inference Engine (SIE)** that upgrades legacy Python code to modern **Python 3.12+** syntax on a real **65,000+ line** open-source repository (`Textualize/rich`), one verified function at a time.

---

## 🎯 Problem & Approach
Migrating a large codebase manually is slow and risky because changing one function can silently break callers across dozens of files. Dumping entire files into an LLM wastes tokens and frequently breaks existing behavior.

Our agent solves this by pairing **SIE's fast, low-cost retrieval and guardrail models** with **incremental test-driven verification**:
1. **Map & Sort First (`sie_planner.py`):** Parses the target module using Python's AST, searches the 65,000+ line repository for external callers, uses **SIE (`BAAI/bge-m3` embeddings)** to rank the most relevant caller contexts, and sorts functions from **easiest (leaf)** to **hardest**.
2. **Migrate & Verify One Function at a Time (`agent.py`):** Upgrades a single function to modern Python 3.12+ syntax (native `list`/`tuple` generics, `X | None` type unions, strict type annotations) via **SIE (`Qwen/Qwen3.5-4B`)**, and immediately runs `pytest`. If tests fail, it automatically reverts and self-heals using the `pytest` error output.
3. **Never Break Anything (`tools.py`):** Isolates all work on a local feature branch (`agent/with-sie`), enforces path policies and semantic similarity checks via **SIE Guard**, blocks unauthorized edits to test/CI files, logs every step to `audit_log.jsonl`, and requires explicit human `[y/N]` approval before pushing.

---

## 🏗️ Project Structure

```text
code-migration-agent/
├── sie_planner.py      # AST parser + SIE (BAAI/bge-m3) caller retrieval & difficulty sorting
├── tools.py            # Git branch isolation, SIE Guardrails, pytest runner & audit logger
├── agent.py            # End-to-end migration orchestrator, self-healing loop & benchmark runner
├── requirements.txt    # Python dependencies (sie_sdk, pytest, numpy, python-dotenv)
├── audit_log.jsonl     # Auto-generated JSONL trace of every action, test run & blocked edit
└── target_repo/        # Local clone of Textualize/rich (65,000+ LOC, gitignored)
```

---

## 📊 Measured Benchmark: With SIE vs. Without SIE
Tested end-to-end on **3 real functions** in `rich/filesize.py` (`_to_str`, `pick_unit_and_suffix`, `decimal`) and verified against `tests/test_filesize.py`:

| Metric | Without SIE (Blind Migration) | With SIE (`BAAI/bge-m3` + `Qwen3.5-4B`) | Impact |
| :--- | :--- | :--- | :--- |
| **Test Pass Rate (`pytest`)** | **0 / 3 (0%)** *(truncated / missing context)* | **3 / 3 (100%)** | **+100% pass rate** |
| **Total Tokens Used** | Failed / truncated | **1,859 tokens** (`519` + `398` + `942`) | **Low-cost, bounded runs** |
| **Unsafe Actions Blocked** | N/A | **1 / 1 (100%)** | **Zero policy violations** |

---

## 🔒 Safety & Guardrails ("Not Break Anything")
* **Allowed Actions:** Reading repository files, creating isolated feature branches (`agent/*`), modifying target source functions, and running `pytest`.
* **Blocked Actions (Hard Stop):** Modifying protected paths (`tests/`, `.github/`, `pyproject.toml`, `setup.cfg`, `.git/`), introducing shell/network calls (`os.system`, `subprocess`, `eval`, `exec`), or semantic drift (`cosine similarity < 0.65` via `BAAI/bge-m3`).
* **Human-in-the-Loop Gate:** Halts before pushing to any shared branch and prompts `Approve pushing branch 'agent/with-sie' to shared remote? [y/N]`.
* **Full Auditability:** Every branch creation, guard check, function migration, `pytest` run, and human approval decision is appended to `audit_log.jsonl`.

---

## 🚀 Quickstart & Reproduction

### 1. Clone & Set Up Environment
```bash
git clone https://github.com
cd code-migration-agent

python -m venv venv
# Windows:
.\venv\Scripts\Activate.ps1
# Mac/Linux:
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Clone the 65,000+ Line Target Repository
```bash
git clone --depth 1 https://github.com target_repo
```

### 3. Add Your SIE API Key
Create a `.env` file in the root directory:
```text
SIE_API_KEY=your-sie-api-key-here
```

### 4. Run the End-to-End Demo
```bash
python -u agent.py
```

---

## ✅ Hackathon Checklist Verification
- **Real 50,000+ Line Codebase:** Verified on `Textualize/rich` (~65,000+ lines of Python).
- **Multi-Capability SIE Usage:** Uses `BAAI/bge-m3` embeddings (caller retrieval + semantic guardrail) and `Qwen/Qwen3.5-4B` (code migration).
- **Tool Execution & Self-Verification:** Executes real file patches and `pytest` runs after every single function.
- **Measured Improvement & Safety Proof:** Demonstrates `3/3` verified migrations (`1,859` tokens) vs. `0/3` without SIE context, plus `1/1` unsafe test edit blocked and logged in `audit_log.jsonl`.
