# Python Migration Knowledge Seed

This file is illustrative local knowledge, not a substitute for official Python release notes.

## Migration workflow
- Confirm the project's declared minimum and maximum supported Python versions.
- Read official What's New notes for every version boundary being crossed.
- Search for removed/deprecated APIs, changed standard-library behavior and dependency support.
- Add characterization tests before changing behavior-sensitive code.
- Migrate small dependency-aware units and run targeted tests after each unit.
- Run the full suite, type checks, linting and packaging checks before completion.

## Compatibility evidence
- Do not infer compatibility from syntax parsing alone.
- Check third-party package metadata and supported Python classifiers.
- Treat dynamic imports, reflection, monkey-patching and plugin discovery as unknowns.
- Preserve public APIs, serialized formats, CLI contracts, exceptions and side effects.
- Record exact source URL/version and retrieval timestamp when adding external guidance.

## Safety
- Work in a dedicated Git worktree.
- Never edit tests or dependency manifests as a side effect of a code migration.
- Never run model-generated shell commands.
- Require review for public API changes, dependency upgrades, security-sensitive code or low confidence.
