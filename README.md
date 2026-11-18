# Indexed Memory MCP

A local long-term memory server and companion agent Skill. Store full records
in SQLite, search compact index entries, and expand the original only when needed.
Start with an empty database and use the same memory across sessions on one machine.

## Install in Codex

Use Python 3.12 with SQLite FTS5 and the trigram tokenizer. No Python packages
are required. Keep the checkout at a stable path so Codex can launch the server.

From the repository root in PowerShell:

```powershell
$server = (Resolve-Path .\indexed_memory.py).Path
$python = (Get-Command python).Source
codex mcp add indexed-memory -- $python $server
$skillsDir = Join-Path $env:USERPROFILE '.agents\skills'
New-Item -ItemType Directory -Force -Path $skillsDir | Out-Null
Copy-Item -Recurse -LiteralPath .\skills\indexed-memory -Destination $skillsDir
codex mcp list
```

From the repository root in a POSIX shell:

```sh
codex mcp add indexed-memory -- python3 "$PWD/indexed_memory.py"
mkdir -p "$HOME/.agents/skills"
cp -R skills/indexed-memory "$HOME/.agents/skills/"
codex mcp list
```

Start a new Codex session and ask it to use the indexed-memory Skill to
remember a disposable example. In a second session, ask it to recall that
example. This checks the client setup as well as database persistence.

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

## Local data

On Windows, the default location is
`%LOCALAPPDATA%\indexed-memory\memory.sqlite3`. On other systems, it is
`${XDG_DATA_HOME:-$HOME/.local/share}/indexed-memory/memory.sqlite3`.
Append `--db /absolute/path/to/memory.sqlite3` to the server arguments to use a
different file. Keep the database outside the checkout. SQLite records are
stored without application-level encryption. The server uses local stdio
and SQLite, while the client decides how to use text returned by the tools.

## Verify

```sh
python -X utf8 tests/test_indexed_memory.py
```

The test exercises the protocol, an empty database, search by category and
Chinese keywords, source retrieval, persistence across restarts, corrections,
and retries. It uses a temporary database with synthetic records.
