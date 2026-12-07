# SIE-Powered Code Migration Agent

A conservative, incremental Python migration agent for the Agentic Engineering track.
It combines AST-based dependency discovery, SIE-backed retrieval and code generation,
isolated Git worktrees, targeted tests, rollback, and JSONL audit logging.

## What changed in this revision

- SIE client initialization is lazy. Analysis and tests can import modules without an API key.
- Repository paths are explicit (`--repo-dir`); the target repository is not assumed to be bundled.
- AST-based caller indexing replaces line-substring scanning. Dynamic dispatch remains an explicit limitation.
- SIE is used for retrieval/ranking and candidate generation. Embedding similarity is not treated as proof of correctness.
- Each experiment runs in a separate Git worktree. The source checkout is never force-reset.
- Patches are syntax-checked, path-validated, atomically written and rolled back from a saved file snapshot on test failure.
- Tests and project configuration are protected. No remote push is implemented.
- `AGENTS.md` defines behavior-preservation, retrieval, verification and safety rules.

## Requirements

- Python 3.10+ for the agent runtime (the target project's supported version still governs generated code).
- Git installed and available on PATH.
- A clean Git clone of the target repository.
- `SIE_API_KEY` for SIE retrieval and code generation.

## Setup

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell
# .venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
```

Create `.env`:

```dotenv
SIE_API_KEY=your-key
SIE_BASE_URL=https://api.superlinked.com
SIE_EMBEDDING_MODEL=BAAI/bge-m3
SIE_CODER_MODEL=Qwen/Qwen3.5-4B
```

## Run against Textualize/rich

Clone the target separately:

```bash
git clone https://github.com/Textualize/rich.git target_repo
```

Run SIE-enabled migration (defaults to three functions):

```bash
python agent.py --repo-dir target_repo \
  --module rich/filesize.py \
  --test tests/test_filesize.py
```

Run a control experiment without SIE retrieval context plus the SIE experiment:

```bash
python agent.py --repo-dir target_repo \
  --module rich/filesize.py \
  --test tests/test_filesize.py \
  --baseline --max-functions 3
```

Or let the agent clone a repository (destination must not already exist):

```bash
python agent.py --repo-url https://github.com/Textualize/rich.git \
  --repo-dir target_repo \
  --module rich/filesize.py --test tests/test_filesize.py
```

## Safety model

- The source checkout must be clean before a worktree is created.
- Each run creates a new local branch/worktree; it does not overwrite the source checkout.
- Tests, CI, Git metadata and dependency manifests are protected.
- The model cannot issue arbitrary shell commands.
- Low-confidence generations are escalated rather than applied.
- A failed targeted test restores the exact original module content before retry.
- The agent never pushes or merges. Review the worktree diff and run the full repository suite yourself.

## Important limitations

- Static AST caller discovery does not fully resolve reflection, dynamic imports, monkey-patching,
  dependency injection or runtime plugin dispatch.
- Passing one targeted test file is not proof of whole-repository correctness.
- The current demo is Python-focused. Cross-language migration needs language-specific parsers,
  build/test adapters and migration policies.
- The no-SIE control disables SIE caller retrieval/context, but still uses the configured coding
  model. Treat it as a retrieval-context ablation, not a comparison against a different LLM.
- Benchmark numbers must be measured from fresh runs; historical values are not hard-coded as claims.

## Audit

`audit_log.jsonl` records worktree creation, planning, policy decisions, patching, rollback,
pytest outcomes and run completion. Do not commit `.env` or secrets.


## Multi-agent architecture: M1 + M2

The project now includes a LangGraph-based analysis and planning workflow.

### Agents delivered
- Repository Analyst: scans Python files, extracts functions/imports/calls, reads declared Python constraints and dependency manifests.
- Dependency Agent: builds static module-import edges and symbol-reference maps.
- Knowledge Agent: chunks local Markdown/text/Python guidance and retrieves evidence. It uses the existing SIE `encode` interface when configured, with an explicitly labeled lexical fallback.
- Planner Agent: creates dependency-informed migration units, risk labels, priorities and evidence references.

### Orchestrator
`orchestrator/graph.py` coordinates the four agents through typed shared state:
Repository Analyst -> Dependency Agent -> Knowledge Agent -> Planner Agent.

M1/M2 are intentionally **plan-only**. They do not patch source files or run generated code. The previous single-agent executor is preserved as `legacy_agent.py`; it is not automatically invoked by this new graph.

### Run
```bash
pip install -r requirements.txt
# Optional: configure SIE_API_KEY in .env. Without it, knowledge retrieval uses lexical ranking.
python agent.py --repo-dir ./target_repo --target-version 3.12
```

Optional scope and query:
```bash
python agent.py --repo-dir ./target_repo --target-version 3.12 \
  --scope rich/filesize.py \
  --knowledge-query "Python 3.8 to 3.12 compatibility changes for pathlib and typing"
```

The workflow writes `migration_plan.json`. It includes repository profile, static dependency graph, retrieved evidence and ordered migration units.

### SIE integration boundary
This implementation reuses the uploaded project's `get_sie_client()` and its `client.encode(model, {"text": ...})` interface. It does not invent a SIE reranker API. Current ranking uses cosine similarity over SIE embeddings; lexical fallback is clearly identified in each evidence item. If your SIE account exposes a dedicated reranking capability, add it behind `SIEIntelligence.rank()` after confirming its exact SDK contract.

### M1/M2 limitations
- Static AST analysis is not a complete runtime call graph.
- The seed knowledge file is illustrative; add versioned official docs and your migration playbooks to `knowledge/corpus/`.
- The workflow is Python-focused. Other languages need their own parsers and build/test adapters.
- A migration plan is not proof that a change is correct; implementation and independent verification arrive in later milestones.
