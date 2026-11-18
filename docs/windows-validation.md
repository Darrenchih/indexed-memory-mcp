# Windows Codex validation (2026-11-18)

Historical baseline snapshot. The later physical reboot acceptance is recorded
in [reliability acceptance](reliability-validation.md).

Baseline: `751b5c09bb88d7ac3e9bd44cf845ce805b7a6fbd`.
Python 3.12, local Codex CLI reports 0.165.0. Real desktop-created blank
conversations loaded the installed Skill without a manual skill mention and
called the registered local stdio MCP. Only fictional records were used.
No existing memory database, personal history, or unrelated project content
was imported. Raw local transcripts and machine paths are not committed.

## Observations

- Seed conversation: one project identity fact and two constraints saved.
- Blank conversation, exact prompt `繼續上次的示範目錄`: returned CSV and 17 rows.
- A second project with the same name kept XML and 9 rows in a separate scope.
- The ambiguous prompt asked which project, using compact entries only.
- Chinese alias recall returned the right project. A one-time JSON / two-row
  exception produced no write or correction calls.
- Permanent correction changed alpha's official export to JSON; a new
  conversation found JSON, the old CSV version, and correction provenance.
  Beta remained XML. Database checks confirmed the version links.

## Reproduced defects and comparison

An omitted optional `tags` field discarded aliases during correction.
`tests/test_retrieval.py` was run against the original implementation first:
4/8 cases passed, 5 expected hits returned, 4 missed hits, 0 wrong hits.
After retaining omitted tags: 8/8 cases passed, 9 expected hits returned,
0 misses, 0 wrong hits. Explicit `tags: []` still clears aliases. Search
responses never contain full bodies. The protocol test covers both behaviors.

A desktop recall requested `limit: 20`, exceeding the server maximum of 10.
The Skill now gives explicit search and full-read budgets. Replaying the same
three fictional records with the same exact blank-conversation prompt:

| Measurement | Before | After |
| --- | ---: | ---: |
| Correct constraints recalled | 2 | 2 |
| Wrong constraints applied | 0 | 0 |
| Search calls | 3 | 2 |
| Full reads | 2 | 2 |
| Failed tool calls | 1 | 0 |
| Returned text characters, including error text | 2968 | 1901 |
| Full-body characters within those responses | 174 | 174 |

These are single-run observations, not a statistical guarantee of agent
behavior. Returned characters are MCP response text lengths, not total model
context or token counts. Successful retrieval can increase response size when
previously missed indexes are restored; this is not a regression in accuracy.

## Historical validation boundary

The limitations below describe the earlier validation stage. Later restart evidence is in docs/reliability-validation.md; current trusted hooks and direct desktop new-chat acceptance are in docs/compaction-verification.md.

## Re-run and limits

Run both commands documented in README; CI runs both on Windows and Ubuntu.
Local Windows runs passed. The supplied baseline Actions run passed on both
platforms; updated cross-platform CI has not been run on GitHub in this task.

An isolated synthetic database was used for all desktop behavior checks.
The final global MCP registration points to a different, newly created empty
production database. Installation preserved other MCP registrations.

Full Codex desktop shutdown/relaunch and Windows reboot were not performed.
The active coordinating chat runs in that desktop app, so closing it would
interrupt observation and coordination. Separate blank conversations and
fresh stdio server processes verify discovery and persistence at those layers,
but cannot establish the full application-restart acceptance criterion.
A manual restart followed by the same prompt against the synthetic database
remains necessary. The installed production database intentionally contains
none of the fictional test data.
