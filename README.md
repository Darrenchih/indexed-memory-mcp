# Indexed Memory MCP

A local long-term memory server and companion agent Skill. Store full records
in SQLite, search compact index entries, and expand the original only when needed.
Start with an empty database and use the same memory across sessions on one machine.

An optional [instructions-only Plugin](docs/portable-plugin.md) packages the
generic Skill without any database, account connection or machine configuration.
It needs no separate phone app. Installing this package does not itself add
persistent storage or guarantee availability in every ChatGPT/mobile conversation.

## Install in Codex

Use Python 3.12 with SQLite FTS5 and the trigram tokenizer. No Python packages
are required. Keep the checkout at a stable path so Codex can launch the server.

From the repository root in PowerShell:

```powershell
$install = Join-Path $env:LOCALAPPDATA 'Programs\indexed-memory-mcp'
New-Item -ItemType Directory -Force -Path $install | Out-Null
Copy-Item -LiteralPath .\indexed_memory.py -Destination $install
$server = Join-Path $install 'indexed_memory.py'
$python = (Get-Command python).Source
$db = Join-Path $env:LOCALAPPDATA 'indexed-memory\production\memory.sqlite3'
codex mcp add indexed-memory -- $python $server --db $db
$skillsDir = Join-Path $env:USERPROFILE '.agents\skills'
New-Item -ItemType Directory -Force -Path $skillsDir | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $skillsDir 'indexed-memory') | Out-Null
Copy-Item -LiteralPath .\skills\indexed-memory\SKILL.md -Destination (Join-Path $skillsDir 'indexed-memory\SKILL.md')
codex mcp list
```

From the repository root in a POSIX shell:

```sh
codex mcp add indexed-memory -- python3 "$PWD/indexed_memory.py"
mkdir -p "$HOME/.agents/skills"
cp -R skills/indexed-memory "$HOME/.agents/skills/"
codex mcp list
```

The Windows commands use absolute paths and keep the server and database outside
the checkout. Re-run the copy commands to update an installation; start a new
session to load the updated Skill and server. No Python packages are installed.
An existing database is retained, never reset by installation.

For an end-to-end check, temporarily register a separate synthetic database using
the same `codex mcp add` command with a different `--db` path. In a new Codex
conversation ask to remember a fictional project's durable constraints. In a
second blank conversation say only `繼續上次的示範目錄`, without naming the Skill.
Inspect actual `memory_search` / `memory_read` calls rather than trusting an
assistant's claim to remember. Restore the production registration when done.
Test duplicate names, Chinese aliases, temporary exceptions, and permanent
corrections in that synthetic database only. Do not import real conversations.

Desktop blank-conversation auto-discovery was observed with Codex 0.165.0 on
Windows. Follow-up validation observed an actual Windows reboot and desktop
relaunch, then verified automatic Skill loading and MCP calls in new blank chats
using both a renamed project alias and the original short resume phrase. See
[the reliability acceptance report](docs/reliability-validation.md). A stdio
restart alone does not establish this desktop behavior.

For another MCP client, configure a local stdio server with Python as the
command and the absolute path to `indexed_memory.py` as the first argument.
Load the companion Skill if the client supports agent skills.

## Memory model

Each record has a scope, type, title, summary, full body, source, and optional
tags. Types cover preferences, decisions, constraints, progress, facts, and
references. The Skill directs the agent to classify confirmed information
and decide when to recall it.

| Tool | Behavior |
| --- | --- |
| `memory_search` | Returns compact index entries filtered by keywords, scope, or type. Defaults to current records. |
| `memory_read` | Returns an identified record with the full body, source, and version links. |
| `memory_write` | Saves a record and its index in one transaction. |
| `memory_correct` | Saves a replacement and preserves the prior version for historical lookup. |

Corrections retain tags (including aliases) when `tags` is omitted. Supply an
explicit list to replace them, or `[]` to clear them. Scope stays unchanged.
The Skill starts searches with five candidates, never exceeds the server's ten
candidate maximum, and budgets three searches and two full reads per recall pass.
Ambiguous project names require scope clarification before applying constraints.

## Local data

On Windows, the default location is
`%LOCALAPPDATA%\indexed-memory\memory.sqlite3`. On other systems, it is
`${XDG_DATA_HOME:-$HOME/.local/share}/indexed-memory/memory.sqlite3`.
The Windows installation commands above explicitly select
`%LOCALAPPDATA%\indexed-memory\production\memory.sqlite3` instead.
Append `--db /absolute/path/to/memory.sqlite3` to the server arguments to use a
different file. Keep the database outside the checkout. SQLite records are
stored without application-level encryption. The server uses local stdio
and SQLite, while the client decides how to use text returned by the tools.

## Verify

```sh
python -X utf8 tests/test_indexed_memory.py
python -X utf8 tests/test_retrieval.py
```

The test exercises the protocol, an empty database, search by category and
Chinese keywords, source retrieval, persistence across restarts, corrections,
and retries. It uses a temporary database with synthetic records.
The retrieval regression also measures correct hits, wrong hits, misses, and
returned index characters across eight synthetic cases. Character counts are
response sizes, not tokenizer counts or total model context.
## Maintenance and recovery

On Windows, `powershell -ExecutionPolicy Bypass -File .\install.ps1` installs the
server, maintenance CLI and Skill at stable paths, checks Python/FTS5, and
registers the explicit production database. Parameters `-DatabasePath`,
`-InstallDirectory` and `-SkillsDirectory` support alternate installations.
Installation retains existing databases; start a fresh Codex conversation.

Run the following with the installed Python and `memory_admin.py`:

```powershell
$admin = Join-Path $env:LOCALAPPDATA 'Programs\indexed-memory-mcp\memory_admin.py'
$db = Join-Path $env:LOCALAPPDATA 'indexed-memory\production\memory.sqlite3'
python $admin diagnose --db $db
python $admin check --db $db
python $admin backup --db $db --to C:\memory-backups\memory-20261118.sqlite3
python $admin restore --from C:\memory-backups\memory-20261118.sqlite3 --to C:\memory-backups\restored.sqlite3
```

Backup and restore refuse existing destination files, symlinks and SQLite
sidecars, including the live DB. SQLite writes only a private staging snapshot;
the final destination is exclusively created without opening its sidecars.
To use a restored database, register its path with `codex mcp add` and start a
new session. Health checks validate the supported schema, SQLite, version foreign keys and the FTS
external-content index. The FTS integrity command requires database write access;
it is rolled back without changing records. Diagnostics return runtime and file
status, never record bodies. A missing file is not created by maintenance.

## Stable identities and bounded recall

`memory_scope_upsert` registers a stable `project:<id>` or `workspace:<id>`,
display name, known aliases, optional paths and source. Rename/relocation retains
prior names and paths. Paths are identifiers, not permission to scan directories.
`memory_scope_search` returns bounded identity candidates and flags ambiguity.
Existing records work without registration. Never use a display name as proof
that two projects are identical.

`memory_search` and `memory_scope_search` default to 4000 serialized content-text
characters and five matches; `max_chars` accepts 512 through 16000. Truncated
candidate sets are flagged; they are not proof of unique identity. Search entries
remain whole and contain no body. `memory_read` defaults to 4000 characters and
returns `body_truncated`, `body_offset`, and `next_offset`; continue explicitly
when details require another body chunk. Internal corrections and amendments
always preserve the complete original body regardless of read chunking.

`memory_amend` adds a confirmed supplement as a new version retaining the prior
body. `memory_correct` permanently replaces it. Previous versions retain their
sources and version links. Writes with `lifetime: session` are rejected: a
one-time exception belongs in conversation context. This guard depends on the
agent classifying the user's intent correctly; the server does not guess it from
natural language. Concurrent conflicting corrections have a single winner;
repeat identical requests are idempotent and never revive superseded versions.

## Extended validation

```sh
python -X utf8 tests/run_all.py
python -X utf8 scripts/evaluate_agents.py --server indexed_memory.py --output /absolute/synthetic-results --repeats 3
```

The local suite is offline and uses disposable synthetic databases. The optional
agent runner launches fresh authenticated local Codex CLI sessions, makes a fresh
synthetic database per case, ignores user MCP configuration, and does not alter
production registration. Run it with the installed companion Skill; preserve a
baseline Skill/server to compare versions. Results include actual MCP calls,
expected constraints, forbidden writes, returned characters and tool failures.
Zero runs, unknown cases and output paths inside the checkout are rejected.
Saved transcripts belong outside the checkout. CLI results are not desktop
restart or reboot evidence; desktop acceptance is recorded separately.

The character budget covers the serialized JSON document in MCP `content[0].text`,
including its metadata and escaped body. It excludes the surrounding MCP and
JSON-RPC wire envelopes. Identity search also cross-checks unregistered current
record scopes, so partial registration cannot hide a same-name legacy project.


## Recovery after repeated context compaction

The companion Skill treats conversation summaries as cached hints. When a
resumed answer depends on earlier project rules, it revalidates the current
scoped index through MCP before using those rules. An explicit project name
always takes precedence over a previous scope hint. Ambiguous or missing evidence
requires clarification; temporary exceptions never become permanent records.

Optional Codex lifecycle hooks restore a small recovery instruction after each
root compaction, at session start/resume, and for memory-dependent user prompts:

```powershell
powershell.exe -NoProfile -File .\install.ps1 -EnableRecoveryHooks
```

Default locations are `%LOCALAPPDATA%\Programs\indexed-memory-mcp`,
`%LOCALAPPDATA%\indexed-memory\production\memory.sqlite3`,
`%USERPROFILE%\.agents\skills\indexed-memory\SKILL.md`,
`%USERPROFILE%\.codex\hooks.json`, and
`%LOCALAPPDATA%\indexed-memory\recovery` for disposable session hints.
Use `-CodexHome` for a different Codex profile; MCP registration and hook
installation target that same profile. Existing unrelated hooks are preserved;
a changed existing hooks file is backed up next to it.

**Installation does not grant hook trust.** Review the three definitions named
`Indexed memory recovery` in Codex Hooks and approve their exact definitions.
Until trusted, Codex skips them; the Skill alone cannot guarantee automatic
recovery. Changing a hook definition can require renewed approval. The tested
Windows desktop backend was 0.169.0-alpha.11.1. Older hosts without these events
need their own compatibility verification.

The helper never opens chat transcripts. It stores only up to three scope IDs,
ambiguity/temporary flags, a compaction count and a hashed turn ID under a hashed
session ID. These are lookup hints, not evidence or long-term memory. Updates
are atomic and serialized with OS locks. Subagent events are ignored. Each
recovery uses at most three searches, two body reads and 8,000 returned text
characters. Lifecycle execution is deterministic when supported and trusted;
model compliance remains behavior requiring measurement.

To disable recovery, remove only the three owned handler groups from hooks.json
(or restore the installer's backup if no later hook changes need preserving).
Keep unrelated handlers. The helper and recovery state directory can then be
removed; the production database is independent and is retained.

### Real compaction evaluation

```powershell
python -X utf8 scripts/evaluate_compaction.py --codex C:\path\to\codex.exe --output C:\synthetic-results --rounds 5 --recovery --probes
```

The runner uses the public app-server protocol and waits for actual completed
contextCompaction events. It creates a temporary Codex profile, synthetic SQLite
DB and a copy of only the selected companion guide; it does not copy auth files,
user hooks, configuration or history. Existing host access credentials are passed
in memory through the documented external-auth API. Only the runner's reviewed
session hooks receive a test-only trust bypass; production trust is unchanged.
Each round changes a synthetic confirmed rule outside the chat, so an unchanged
answer fails. Scoring requires actual scoped MCP evidence and the final answer,
counts text returned, rejects writes/errors and checks temporary exceptions,
same-name ambiguity, unknown projects and unrelated prompts. Use `--skill` to
select a saved baseline guide and omit `--recovery` for comparison. Traces must
stay outside the checkout and can be deleted after inspection.

App-server tests exercise the installed desktop backend executable; they do not
prove that the desktop UI has approved the production hook definitions, or that
every future compaction/model/prompt will behave correctly. See the verification
report for measured outcomes and remaining activation steps.

References: [Codex hooks](https://learn.chatgpt.com/docs/hooks),
[public app-server protocol](https://learn.chatgpt.com/docs/app-server).
