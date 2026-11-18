# Reliability acceptance — 2026-11-18

The original project remains stdlib-only Python 3.12 and SQLite. Existing records
and the four core tools remain compatible. New tools provide stable identities
and typed supplements. Production data is separate from every synthetic run.

## Verified locally

- Offline suite: original protocol checks, eight retrieval cases, 15 reliability
  tests, nine maintenance tests, nine evaluator tests, and one actual Windows
  PowerShell 5.1 installer test passed. The 5.1 test stubs only external Codex
  registration; copying, Python/SQLite validation and diagnostics run for real.
  The same installer also ran against the actual local Codex registration.
- Stable identity survives rename/relocation; old aliases work. Same-name
  registered and unregistered projects remain distinct. Exact IDs do not become
  ambiguous merely because another ID has the same prefix.
- Body chunks reconstruct the original, while the entire serialized JSON in
  MCP content[0].text remains inside max_chars. Outer transport envelopes are
  excluded. Search entries stay whole and never include bodies.
- Session-only writes are rejected. Supplements preserve the complete prior
  body and their own source. Permanent replacements retain old versions. Two
  conflicting clients have one winner; stale retries never revive an old rule.
- Interrupted legacy schema migration rolls back. Original IDs/bodies/sources
  and inferred replacement types survive a later successful upgrade.
- Backup/restore preserve data and search, reject missing/corrupt/unsupported
  source databases, occupied destinations, and existing SQLite sidecars. SQLite
  opens only a private staging destination; it never opens final sidecars.

## Strict real-agent comparison

Seven natural-language cases, three fresh local Codex CLI sessions each, on both
versions. Each session starts from a fresh synthetic database. The scorer checks
actual tool calls, exact limit 17 rather than substring 170, both ambiguous scope
candidates or honest truncation, real database deltas, sources, version links,
change type and operation. A no-memory case prevents invented recall. All traces
are outside Git. No existing history or memory database was imported.

| Measurement | Baseline | Updated |
| --- | ---: | ---: |
| Passing cases | 18/21 | 21/21 |
| Wrong returned project scopes | 0 | 0 |
| Tool errors | 0 | 0 |
| Body-read calls | 15 | 3 |
| Returned content-text characters | 12567 | 12139 |
| Body reads in six ordinary recall runs | 6 | 0 |
| Characters in six ordinary recall runs | 4212 | 3688 |

The three baseline failures are the new explicit supplement-operation/type
contract: baseline preserved the text by using replacement but could not label
it as a supplement. They are not three lost-memory incidents. Character reduction
is modest for these short records; identity checks and new version/chunk metadata
also have a cost. These repeated observations do not guarantee model behavior.

## Actual desktop observations

A real desktop-created test chat registered a fictional stable identity and saved
CSV/17-row constraints. A follow-up renamed and moved that project while keeping
the stable scope. A separate blank desktop chat, prompted only in natural language
with the new name, called the installed MCP and recalled CSV/17 correctly. No full
body was expanded in that recall. The chat was created using the desktop thread
tool, not an automated mouse action. It had normal machine-level instructions
but no copied prior conversation or manual Skill mention.

## Verified physical restart acceptance

Windows reboot and desktop shutdown/relaunch were observed from changed Windows
boot time and desktop process identity/start time, compared with a saved local
checkpoint. A new desktop blank chat after reboot received only the natural
renamed-project prompt, automatically read the installed Skill, called the MCP
twice and correctly recalled UTF-8 CSV and the 17-row cap (740 returned text
characters, no body reads and no writes).

A second, independent post-reboot blank chat received exactly
`繼續上次的示範目錄`, without a Skill mention, answers, or copied conversation.
It resolved the old name to the renamed project, read the Skill and used the MCP,
then correctly recalled CSV and 17 rows. It expanded no body and made no writes.
Both chats were created through the desktop thread tool and retained normal
machine-level instructions; these are actual desktop observations, not CLI or
protocol substitutes. Local JSON evidence and the read-only verifier are retained
outside Git. The verifier reports Windows reboot, application restart and fresh
blank recall as passed. No real conversation history was imported.

The final global MCP registration is restored to the empty production database.
The earlier local-only boundary is superseded by the latest desktop acceptance
and publication entry in docs/compaction-verification.md. At that earlier stage,
updated GitHub matrix execution remained pending;
the supplied original Actions run had already passed Windows and Ubuntu.
