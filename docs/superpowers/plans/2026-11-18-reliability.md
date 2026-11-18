# Local memory reliability implementation plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Implement and validate the six agreed improvements in one task.
**Architecture:** Extend the stdlib SQLite server and companion Skill; keep maintenance and synthetic agent evaluation separate.
**Tech Stack:** Python 3.12, SQLite FTS5, PowerShell, installed Codex.
**Spec:** docs/superpowers/specs/2026-11-18-reliability-design.md

## Global Constraints
- Python 3.12, stdlib only, local SQLite and existing tools.
- No personal history or existing databases enter tests. Production stays empty.
- No overwrites of live databases.

## Review Focus
- Legacy DB upgrades retain old records and version links.
- Shared aliases and truncated candidate sets must never resolve to a guessed project.
- Character caps include serialized metadata; partial bodies are explicit.
- Concurrent correction and retry cannot revive obsolete versions.
- Missing/corrupt/occupied backup targets fail without overwriting files.

### Task 1: Stable scopes, bounded reads, version semantics
Files: indexed_memory.py, tests/test_reliability.py, tests/test_indexed_memory.py.
Interfaces: scope_upsert(scope,name,source,aliases=[],paths=[]); scope_search(query,limit=5,max_chars=4000); search(...,max_chars=4000); read(id,max_chars=4000,offset=0); amend(id,note,summary,source,lifetime='long_term'); save/correct lifetime defaults long_term.
- [x] Write and run failing tests for scope rename/relocation/collisions, exact budgets/chunking, session rejection, amendments, legacy upgrade, concurrent corrections and retry.
- [x] Implement additive schema and interfaces, expose MCP tools, retain original API behavior.
- [x] Run original protocol, retrieval, and reliability tests; commit.

### Task 2: Maintenance and installation
Files: memory_admin.py, tests/test_maintenance.py, install.ps1, README.md.
Interfaces: CLI check --db PATH; backup --db PATH --to NEW; restore --from BACKUP --to NEW; diagnose --db PATH.
- [x] Write and run failing tests for absent/corrupt DB, consistent backup, restore to new file, occupied/same target rejection, FTS consistency and no content in diagnostics.
- [x] Implement CLI and stable-path installer, document recovery; run full suite; commit.

### Task 3: Skill and repeated synthetic agent evaluation
Files: skills/indexed-memory/SKILL.md, tests/agent_cases.json, scripts/evaluate_agents.py.
- [x] Preserve baseline server/Skill outside Git; define literal expected scopes/formats/limits and allowed writes for each case.
- [x] Test baseline before wording changes, update bounded summary-first recall, identities and change semantics, run same cases repeatedly; inspect traces, commit.
- [x] Install verified files; perform actual desktop blank-conversation tests separately.

### Task 4: Restart acceptance, review and deliver
- [ ] Inspect desktop lifecycle and safe recovery boundary; persist evidence before any restart. Observe true shutdown/relaunch if the environment supports recovery; report any external blocker precisely.
- [x] Restore global registration to the empty production database; verify file hashes, all tests, clean commits, and export review patch/report.
- [x] One fresh whole-branch reviewer, resolve significant findings with regression tests.
