# Local memory reliability design

The user authorized implementing all six improvement areas in one task. Continue the existing dedicated checkout and branch; preserve Python 3.12, stdlib only, local SQLite and existing tools. No personal history or existing databases enter tests. Production stays empty.

Approach: extend the current relational model, rather than adding vectors or graph traversal. Stable scope IDs identify projects independently of names, aliases, and paths. Explicit scope registration is optional for legacy records. Never merge same-name scopes. Rename retains prior names and paths as aliases.

Search/read responses have actual serialized character caps. Search returns whole compact entries and an explicit truncation flag, never silent partial records; read supports bounded body chunks. Complete index summaries can answer ordinary recall without full reads. Sources/conflicts/details justify expansion.

Write/correct/amend reject explicitly session-only lifetimes. Corrections replace; amendments create a version retaining the old body plus the note. Existing single-successor SQLite constraint and transaction protect concurrent corrections. Old versions and sources remain accessible.

A separate maintenance CLI checks existing databases without creating missing files, makes consistent backups, restores only to a new file, and reports runtime/SQLite capabilities without exposing records. No overwrites of live databases.

A synthetic regression corpus covers multiple Chinese expressions, aliases, duplicate projects, temporary exceptions, corrections, and no-memory questions. Agent tests run fresh sessions and record tool use, expected answers, writes, response characters, and errors. Desktop tests remain distinguished from CLI and protocol tests. Full desktop restart and OS restart require observed evidence; no substitute counts as success.
