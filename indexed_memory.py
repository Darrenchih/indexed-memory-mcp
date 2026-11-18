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
TOOLS = [
    tool("memory_search", "Find compact index entries. Current entries only by default. "
         "Use one or a few keywords, preferably with an exact scope.",
         {"query": string("Keywords, entity names, or aliases.", 160),
          "scope": SCOPE, "kind": KIND,
          "limit": {"type": "integer", "minimum": 1, "maximum": 10},
          "include_history": {"type": "boolean"}}, (), True),
    tool("memory_read", "Read one saved record with its source and version links.", {"id": ID}, ("id",), True),
    tool("memory_write", "Save a confirmed record and its index in one local transaction.",
         TEXT_FIELDS, TEXT_FIELDS.keys() - {"tags"}),
    tool("memory_correct", "Replace the current version while retaining the original. "
         "Keep the scope and provide the complete corrected record. "
         "Omitted tags retain existing aliases; an explicit empty list removes them.",
         {"id": ID, **{key: value for key, value in TEXT_FIELDS.items() if key != "scope"}},
         (TEXT_FIELDS.keys() - {"scope", "tags"}) | {"id"}),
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
        if not value.strip() or len(value) > schema.get("maxLength", 12000):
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
        """)

    @staticmethod
    def entry(row):
        result = dict(row)
        result["tags"] = json.loads(result["tags"])
        result["status"] = "current" if result["superseded_by"] is None else "superseded"
        return result

    def read(self, id):
        row = self.db.execute("""
            SELECT m.id, m.scope, m.kind, m.title, m.summary, m.body, m.source, m.tags,
                   m.created_at, m.supersedes, newer.id AS superseded_by
            FROM memory m LEFT JOIN memory newer ON newer.supersedes = m.id
            WHERE m.id = ?
        """, (id,)).fetchone()
        if row is None:
            raise ValueError("No memory with that ID.")
        return self.entry(row)

    def search(self, query="", scope=None, kind=None, limit=5, include_history=False):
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
        terms = list(dict.fromkeys(re.split(r"\s+", normalized(query)))) if query else []
        # Two-character terms are common in Chinese and are below the trigram minimum.
        if terms and all(len(term) >= 3 for term in terms):
            filters.append("m.id IN (SELECT rowid FROM memory_fts WHERE memory_fts MATCH ?)")
            parameters.append(" OR ".join('"' + term.replace('"', '""') + '"' for term in terms))
        scores = []
        for term in terms:
            scores.append("CASE WHEN instr(m.search_text, ?) > 0 THEN 1 ELSE 0 END")
        rank = " + ".join(scores) or "0"
        where = " AND ".join(filters) or "1"
        rows = self.db.execute(f"""
            WITH candidates AS (
                SELECT m.id, m.scope, m.kind, m.title, m.summary, m.source, m.tags,
                       m.created_at, m.supersedes, newer.id AS superseded_by, ({rank}) AS score
                FROM memory m LEFT JOIN memory newer ON newer.supersedes = m.id
                WHERE {where}
            )
            SELECT * FROM candidates WHERE score > 0 OR ? = 0
            ORDER BY score DESC, id DESC LIMIT ?
        """, (*terms, *parameters, len(terms), limit)).fetchall()
        return {"matches": [self.entry(row) for row in rows]}

    def save(self, scope, kind, title, summary, body, source, tags=(), supersedes=None):
        scope = normalized(scope)
        title, summary, body, source = (text.strip() for text in (title, summary, body, source))
        tags = sorted({normalized(value) for value in tags})
        tag_json = json.dumps(tags, ensure_ascii=False)
        values = (scope, kind, title, summary, body, source, tag_json)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if supersedes is not None:
                previous = self.read(supersedes)
                if previous["superseded_by"] is not None:
                    successor = self.read(previous["superseded_by"])
                    if all(successor[key] == value for key, value in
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
                INSERT INTO memory (scope, kind, title, summary, body, source, tags, search_text, supersedes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (*values, search_text, supersedes))
            return {"id": row.lastrowid, "created": True, "status": "current"}

    def correct(self, id, **record):
        previous = self.read(id)
        if "tags" not in record:
            record["tags"] = previous["tags"]
        return self.save(scope=previous["scope"], supersedes=id, **record)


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
            "serverInfo": {"name": "indexed-memory", "version": "0.1.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        handlers = {"memory_search": memory.search, "memory_read": memory.read,
                    "memory_write": memory.save, "memory_correct": memory.correct}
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
