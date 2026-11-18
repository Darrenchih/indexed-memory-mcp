"""Local, dependency-free MCP server for indexed long-term memory."""

import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata


KINDS = ("preference", "decision", "constraint", "progress", "fact", "reference")
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def string(description, maximum):
    return {"type": "string", "description": description, "minLength": 1, "maxLength": maximum}


SCOPE = string("Stable scope such as personal, project:catalog, or workspace:design.", 100)
KIND = {"type": "string", "enum": list(KINDS)}
TEXT_FIELDS = {
    "scope": SCOPE,
    "kind": KIND,
    "title": string("Short name of this single memory.", 120),
    "summary": string("Short index entry that preserves important conditions.", 320),
    "body": string("Full memory record, including any qualifications.", 12000),
    "source": string("Where the memory came from. Use a real source locator or user confirmation.", 300),
    "tags": {
        "type": "array",
        "items": string("Topic, entity, alias, or alternate spelling.", 60),
        "maxItems": 12,
    },
}


def tool(name, description, fields, required, read_only=False):
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object", "properties": fields, "required": list(required),
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": read_only,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    }


ID = {"type": "integer", "minimum": 1}
CHAR_BUDGET = {"type": "integer", "minimum": 512, "maximum": 16000}
LIFETIME = {"type": "string", "enum": ["long_term", "session"],
            "description": "Only long_term can be persisted. Keep session-only exceptions in the conversation."}
ALIASES = {"type": "array", "items": string("Known name, alias, or path.", 300), "maxItems": 20}
TOOLS = [
    tool("memory_search", "Find compact index entries. Current entries only by default. "
         "Use one or a few keywords, preferably with an exact scope.",
         {"query": {**string("Keywords, entity names, or aliases. Omit for scoped listing.", 160), "minLength": 0},
          "scope": SCOPE, "kind": KIND,
          "limit": {"type": "integer", "minimum": 1, "maximum": 10},
          "include_history": {"type": "boolean"}, "max_chars": CHAR_BUDGET}, (), True),
    tool("memory_read", "Read a bounded body chunk, source and version links. "
         "Only expand for details, conflicts or provenance. Follow next_offset if needed.",
         {"id": ID, "max_chars": CHAR_BUDGET,
          "offset": {"type": "integer", "minimum": 0, "maximum": 12000}}, ("id",), True),
    tool("memory_write", "Save a confirmed record and its index in one local transaction.",
         {**TEXT_FIELDS, "lifetime": LIFETIME}, TEXT_FIELDS.keys() - {"tags"}),
    tool("memory_correct", "Replace the current version while retaining the original. "
         "Keep the scope and provide the complete corrected record. "
         "Omitted tags retain existing aliases; an explicit empty list removes them.",
         {"id": ID, "lifetime": LIFETIME,
          **{key: value for key, value in TEXT_FIELDS.items() if key != "scope"}},
         (TEXT_FIELDS.keys() - {"scope", "tags"}) | {"id"}),
    tool("memory_amend", "Add a durable supplement while preserving the previous body in a new version.",
         {"id": ID, "note": string("Confirmed supplementary information.", 6000),
          "summary": TEXT_FIELDS["summary"], "source": TEXT_FIELDS["source"], "lifetime": LIFETIME},
         ("id", "note", "summary", "source")),
    tool("memory_scope_upsert", "Register a stable project/workspace identity or rename it. "
         "Old names, aliases and paths are retained. Never merge projects merely because names match.",
         {"scope": SCOPE, "name": string("Current display name.", 120),
          "source": TEXT_FIELDS["source"], "aliases": ALIASES, "paths": ALIASES},
         ("scope", "name", "source")),
    tool("memory_scope_search", "Resolve a known project name, alias, stable scope or path. "
         "If ambiguous or truncated, clarify before applying records.",
         {"query": string("Name, alias, stable scope or path.", 300),
          "limit": {"type": "integer", "minimum": 1, "maximum": 10}, "max_chars": CHAR_BUDGET},
         ("query",), True),
]
for definition in TOOLS:
    definition["inputSchema"]["required"].sort()


def validate(value, schema, name="arguments"):
    kind = schema["type"]
    expected = {"string": str, "integer": int, "boolean": bool, "object": dict, "array": list}[kind]
    if type(value) is not expected:
        raise ValueError(f"{name} must be a {kind}")
    if kind == "object":
        fields = schema["properties"]
        missing = set(schema["required"]) - value.keys()
        extra = value.keys() - fields.keys()
        if missing or extra:
            raise ValueError(f"Missing fields: {sorted(missing)}. Unknown fields: {sorted(extra)}.")
        for key, item in value.items():
            validate(item, fields[key], key)
    elif kind == "string":
        if len(value.strip()) < schema.get("minLength", 1) or len(value) > schema.get("maxLength", 12000):
            raise ValueError(f"{name} is empty or too long")
        if "enum" in schema and value not in schema["enum"]:
            raise ValueError(f"{name} must be one of: {', '.join(schema['enum'])}")
    elif kind == "array":
        if len(value) > schema["maxItems"]:
            raise ValueError(f"{name} contains too many items")
        for item in value:
            validate(item, schema["items"], name)
    elif kind == "integer" and not schema["minimum"] <= value <= schema.get("maximum", 2**63 - 1):
        raise ValueError(f"{name} is outside the supported range")


class Memory:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS memory (
                id INTEGER PRIMARY KEY,
                scope TEXT NOT NULL,
                kind TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                body TEXT NOT NULL,
                source TEXT NOT NULL,
                tags TEXT NOT NULL,
                search_text TEXT NOT NULL,
                supersedes INTEGER UNIQUE REFERENCES memory(id),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            );
            CREATE INDEX IF NOT EXISTS memory_scope_kind ON memory(scope, kind);
            CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
                search_text, content='memory', content_rowid='id', tokenize='trigram'
            );
            CREATE TRIGGER IF NOT EXISTS memory_fts_insert AFTER INSERT ON memory BEGIN
                INSERT INTO memory_fts (rowid, search_text) VALUES (new.id, new.search_text);
            END;
            CREATE TABLE IF NOT EXISTS scope_identity (
                scope TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                aliases TEXT NOT NULL,
                paths TEXT NOT NULL,
                source TEXT NOT NULL
            );
        """)
        # Additive migration: preserve all existing IDs, bodies and version links.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if "change_type" not in {row[1] for row in self.db.execute("PRAGMA table_info(memory)")}:
                self.db.execute("ALTER TABLE memory ADD COLUMN change_type TEXT NOT NULL DEFAULT 'original'")
                self.db.execute("UPDATE memory SET change_type='replacement' "
                                "WHERE supersedes IS NOT NULL AND change_type='original'")

    @staticmethod
    def bounded_matches(matches, max_chars, more=False, scope_results=False):
        result = {"matches": [], "truncated": more}
        if scope_results:
            result["ambiguous"] = more or len(matches) > 1
        for item in matches:
            result["matches"].append(item)
            if len(json.dumps(result, ensure_ascii=False)) > max_chars:
                result["matches"].pop()
                result["truncated"] = True
                if scope_results:
                    result["ambiguous"] = True
                break
        return result

    def scope_upsert(self, scope, name, source, aliases=(), paths=()):
        scope = normalized(scope)
        if not scope.startswith(("project:", "workspace:")) or not scope.split(":", 1)[1]:
            raise ValueError("A project: or workspace: stable scope is required.")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            old = self.db.execute("SELECT * FROM scope_identity WHERE scope = ?", (scope,)).fetchone()
            names = {normalized(a) for a in aliases} | {normalized(name)}
            locations = {normalized(p.replace('\\', '/')) for p in paths}
            if old:
                names.update(json.loads(old["aliases"]))
                names.add(normalized(old["name"]))
                locations.update(json.loads(old["paths"]))
            if len(names) > 40 or len(locations) > 40:
                raise ValueError("Identity alias/path capacity reached; use a more specific stable scope.")
            self.db.execute("""INSERT INTO scope_identity VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(scope) DO UPDATE SET name=excluded.name, aliases=excluded.aliases,
                    paths=excluded.paths, source=excluded.source""",
                (scope, name.strip(), json.dumps(sorted(names), ensure_ascii=False),
                 json.dumps(sorted(locations), ensure_ascii=False), source.strip()))
        return {"scope": scope, "name": name.strip(), "registered": True}

    def scope_search(self, query, limit=5, max_chars=4000):
        term = normalized(query.replace('\\', '/'))
        raw_term = normalized(query)
        escaped = json.dumps(term, ensure_ascii=False)[1:-1]
        exact = self.db.execute("SELECT * FROM scope_identity WHERE scope=?", (raw_term,)).fetchone()
        legacy_exact = self.db.execute("SELECT 1 FROM memory WHERE scope=? LIMIT 1", (raw_term,)).fetchone()
        if raw_term.startswith(("project:", "workspace:")) and (exact or legacy_exact):
            rows = [exact] if exact else []
            legacy_scopes = [raw_term] if not exact else []
            more = False
        else:
            # Include unregistered current records during gradual adoption;
            # registration alone cannot prove that a display name is unique.
            rows = self.db.execute("""SELECT * FROM scope_identity
                WHERE instr(scope, ?) OR instr(lower(name), ?) OR instr(aliases, ?) OR instr(paths, ?)
                ORDER BY scope LIMIT ?""", (term, term, escaped, escaped, limit + 1)).fetchall()
            legacy_rows = self.db.execute("""SELECT DISTINCT m.scope FROM memory m
                LEFT JOIN memory newer ON newer.supersedes=m.id
                WHERE newer.id IS NULL AND
                    (instr(m.search_text, ?) OR instr(m.search_text, ?) OR instr(m.search_text, ?))
                ORDER BY m.scope LIMIT ?""",
                (raw_term, term, term.replace('/', '\\'), limit + 1)).fetchall()
            legacy_scopes = [r["scope"] for r in legacy_rows]
            more = len(rows) > limit or len(legacy_rows) > limit
        # instr avoids LIKE wildcard interpretation; no filesystem scanning.
        # Identity lookup is another compact index, not a dump of every old path.
        candidates = {scope: {"scope": scope, "registered": False} for scope in legacy_scopes}
        for row in rows:
            aliases = [a for a in json.loads(row["aliases"]) if term in a]
            paths = [p for p in json.loads(row["paths"]) if term in p]
            candidates[row["scope"]] = {"scope": row["scope"], "name": row["name"], "source": row["source"],
                                        "aliases": aliases[:2], "paths": paths[:1], "registered": True}
        matches = [candidates[scope] for scope in sorted(candidates)]
        return self.bounded_matches(matches[:limit], max_chars, more or len(matches) > limit, True)

    @staticmethod
    def entry(row):
        result = dict(row)
        result["tags"] = json.loads(result["tags"])
        result["status"] = "current" if result["superseded_by"] is None else "superseded"
        return result

    def _read(self, id):
        row = self.db.execute("""
            SELECT m.id, m.scope, m.kind, m.title, m.summary, m.body, m.source, m.tags,
                   m.created_at, m.supersedes, m.change_type, newer.id AS superseded_by
            FROM memory m LEFT JOIN memory newer ON newer.supersedes = m.id
            WHERE m.id = ?
        """, (id,)).fetchone()
        if row is None:
            raise ValueError("No memory with that ID.")
        return self.entry(row)

    def read(self, id, max_chars=4000, offset=0):
        result = self._read(id)
        body = result["body"]
        if offset > len(body):
            raise ValueError("Body offset is beyond the record.")
        result.update(body="", body_offset=offset, body_truncated=True, next_offset=offset)
        if len(json.dumps(result, ensure_ascii=False)) >= max_chars:
            raise ValueError("Record metadata exceeds max_chars; increase the budget.")
        low, high = 0, len(body) - offset
        while low < high:
            count = (low + high + 1) // 2
            result.update(body=body[offset:offset+count], next_offset=offset+count,
                          body_truncated=offset+count < len(body))
            if len(json.dumps(result, ensure_ascii=False)) <= max_chars:
                low = count
            else:
                high = count - 1
        if low == 0 and offset < len(body):
            raise ValueError("No body characters fit; increase max_chars.")
        result.update(body=body[offset:offset+low], next_offset=offset+low,
                      body_truncated=offset+low < len(body))
        return result

    def search(self, query="", scope=None, kind=None, limit=5, include_history=False, max_chars=4000):
        query = normalized(query)
        if not (query or scope or kind):
            raise ValueError("Provide a query, scope, or kind to search.")
        filters, parameters = [], []
        if scope is not None:
            filters.append("m.scope = ?")
            parameters.append(normalized(scope))
        if kind is not None:
            filters.append("m.kind = ?")
            parameters.append(kind)
        if not include_history:
            filters.append("newer.id IS NULL")
        # Keep lexical backslashes for legacy indexes; normalize identity paths
        # independently. Both candidate filtering and ranking use OR tokens.
        terms = list(dict.fromkeys(re.split(r"\s+", normalized(query)))) if query else []
        alias_terms = [json.dumps(term.replace('\\', '/'), ensure_ascii=False)[1:-1] for term in terms]
        # Two-character terms are common in Chinese and are below the trigram minimum.
        if terms and all(len(term) >= 3 for term in terms):
            identity_clause = " OR ".join("instr(aliases, ?) OR instr(paths, ?)" for _ in alias_terms)
            filters.append("(m.id IN (SELECT rowid FROM memory_fts WHERE memory_fts MATCH ?) "
                           "OR m.scope IN (SELECT scope FROM scope_identity WHERE " + identity_clause + "))")
            parameters.append(" OR ".join('"' + term.replace('"', '""') + '"' for term in terms))
            parameters.extend(value for term in alias_terms for value in (term, term))
        scores = []
        for term in terms:
            scores.append("CASE WHEN instr(m.search_text, ?) > 0 OR EXISTS "
                          "(SELECT 1 FROM scope_identity s WHERE s.scope=m.scope AND "
                          "(instr(s.aliases, ?) OR instr(s.paths, ?))) THEN 1 ELSE 0 END")
        rank = " + ".join(scores) or "0"
        where = " AND ".join(filters) or "1"
        rows = self.db.execute(f"""
            WITH candidates AS (
                SELECT m.id, m.scope, m.kind, m.title, m.summary, m.source, m.tags,
                       m.created_at, m.supersedes, m.change_type, newer.id AS superseded_by, ({rank}) AS score
                FROM memory m LEFT JOIN memory newer ON newer.supersedes = m.id
                WHERE {where}
            )
            SELECT * FROM candidates WHERE score > 0 OR ? = 0
            ORDER BY score DESC, id DESC LIMIT ?
        """, (*(value for term, alias in zip(terms, alias_terms) for value in (term, alias, alias)),
               *parameters, len(terms), limit + 1)).fetchall()
        return self.bounded_matches([self.entry(row) for row in rows[:limit]], max_chars, len(rows) > limit)

    def save(self, scope, kind, title, summary, body, source, tags=(), supersedes=None,
             lifetime="long_term", change_type="original"):
        if lifetime != "long_term":
            raise ValueError("A session-only exception cannot be saved in long-term memory.")
        if len(body.strip()) > 12000:
            raise ValueError("Combined body exceeds 12000 characters.")
        scope = normalized(scope)
        title, summary, body, source = (text.strip() for text in (title, summary, body, source))
        tags = sorted({normalized(value) for value in tags})
        tag_json = json.dumps(tags, ensure_ascii=False)
        values = (scope, kind, title, summary, body, source, tag_json)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if supersedes is not None:
                previous = self._read(supersedes)
                if previous["superseded_by"] is not None:
                    successor = self._read(previous["superseded_by"])
                    if successor["change_type"] == change_type and all(successor[key] == value for key, value in
                           zip(("scope", "kind", "title", "summary", "body", "source", "tags"),
                               (*values[:-1], tags))):
                        return {"id": successor["id"], "created": False, "status": successor["status"]}
                    raise ValueError(f"Memory was already superseded by ID {successor['id']}.")
            else:
                duplicate = self.db.execute("""
                    SELECT m.id, newer.id AS superseded_by
                    FROM memory m LEFT JOIN memory newer ON newer.supersedes = m.id
                    WHERE m.scope = ? AND m.kind = ? AND m.title = ? AND m.summary = ?
                      AND m.body = ? AND m.source = ? AND m.tags = ?
                    ORDER BY (newer.id IS NULL) DESC, m.id DESC LIMIT 1
                """, values).fetchone()
                if duplicate:
                    return {"id": duplicate["id"], "created": False,
                            "status": "current" if duplicate["superseded_by"] is None else "superseded"}
            search_text = normalized(" ".join((scope, kind, title, summary, *tags)))
            row = self.db.execute("""
                INSERT INTO memory (scope, kind, title, summary, body, source, tags, search_text, supersedes, change_type)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (*values, search_text, supersedes, change_type))
            return {"id": row.lastrowid, "created": True, "status": "current"}

    def correct(self, id, **record):
        previous = self._read(id)
        if "tags" not in record:
            record["tags"] = previous["tags"]
        return self.save(scope=previous["scope"], supersedes=id, change_type="replacement", **record)

    def amend(self, id, note, summary, source, lifetime="long_term"):
        old = self._read(id)
        return self.save(scope=old["scope"], kind=old["kind"], title=old["title"],
                         summary=summary, body=old["body"] + "\n\nSupplement: " + note.strip(),
                         source=source, tags=old["tags"], supersedes=id,
                         lifetime=lifetime, change_type="supplement")


def dispatch(memory, message):
    identifier = message.get("id")
    method = message.get("method")
    params = message.get("params", {})
    response = {"jsonrpc": "2.0", "id": identifier}
    if "id" not in message:
        return None
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {
            "protocolVersion": version if version in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "indexed-memory", "version": "0.2.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        handlers = {"memory_search": memory.search, "memory_read": memory.read,
                    "memory_write": memory.save, "memory_correct": memory.correct,
                    "memory_amend": memory.amend, "memory_scope_upsert": memory.scope_upsert,
                    "memory_scope_search": memory.scope_search}
        try:
            name = params.get("name")
            definition = next((item for item in TOOLS if item["name"] == name), None)
            if definition is None:
                raise ValueError("Unknown memory tool.")
            arguments = params.get("arguments", {})
            validate(arguments, definition["inputSchema"])
            data = handlers[name](**arguments)
            result = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}
        except ValueError as error:
            result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
        except sqlite3.Error:
            result = {"content": [{"type": "text", "text": "Local database operation failed."}], "isError": True}
    else:
        return {**response, "error": {"code": -32601, "message": "Method not found"}}
    return {**response, "result": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = Path(os.environ["LOCALAPPDATA"]) if os.environ.get("LOCALAPPDATA") else (
        Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    )
    parser.add_argument("--db", type=Path, default=default / "indexed-memory" / "memory.sqlite3")
    args = parser.parse_args()
    memory = Memory(args.db.expanduser())
    try:
        for line in sys.stdin.buffer:
            try:
                message = json.loads(line)
            except (ValueError, UnicodeError):
                output = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            else:
                if (isinstance(message, dict) and message.get("jsonrpc") == "2.0"
                        and isinstance(message.get("method"), str)
                        and isinstance(message.get("params", {}), dict)):
                    output = dispatch(memory, message)
                else:
                    output = {"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32600, "message": "Invalid request"}}
            if output is not None:
                sys.stdout.buffer.write((json.dumps(output, ensure_ascii=False) + "\n").encode("utf-8"))
                sys.stdout.buffer.flush()
    finally:
        memory.db.close()


if __name__ == "__main__":
    main()
