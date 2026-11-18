# Indexed Memory MCP

A local long-term memory server and companion agent Skill. Store full records
in SQLite, search compact index entries, and expand the original only when needed.
Start with an empty database and use the same memory across sessions on one machine.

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
Windows. Full desktop shutdown/relaunch and OS reboot remain separate checks;
neither is established by a successful stdio restart test.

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
