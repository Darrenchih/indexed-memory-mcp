import json
from pathlib import Path
import subprocess
import sys
import tempfile


SERVER = Path(__file__).resolve().parents[1] / "indexed_memory.py"


def request(method, params=None):
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}


def call(tool, **arguments):
    return request("tools/call", {"name": tool, "arguments": arguments})


def run(db, *messages):
    init = request("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                  "clientInfo": {"name": "test", "version": "1"}})
    notification = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    result = subprocess.run(
        [sys.executable, str(SERVER), "--db", str(db)],
        input="".join(json.dumps(message) + "\n" for message in [init, notification, *messages]),
        encoding="utf-8", capture_output=True, check=True, timeout=10,
    )
    assert not result.stderr, result.stderr
    response = [json.loads(line)["result"] for line in result.stdout.splitlines()]
    assert len(response) == len(messages) + 1
    assert response[0]["protocolVersion"] == "2025-11-25"
    return response[1:]


def data(response):
    assert not response.get("isError"), response
    return json.loads(response["content"][0]["text"])


with tempfile.TemporaryDirectory() as temp:
    db = Path(temp) / "memory.sqlite3"
    record = dict(scope="project:demo", kind="constraint", title="示範目錄",
                  summary="Export in CSV", body="Export in CSV, unless a preview is requested.",
                  source="Confirmed in synthetic test", tags=["Catalogue", "目錄"])
    other = dict(record, scope="project:unrelated", kind="preference")
    tools, empty, new, repeat, ignored, bad = run(
        db, request("tools/list"), call("memory_search", query="catalogue"),
        call("memory_write", **record), call("memory_write", **record),
        call("memory_write", **other), call("memory_write", **dict(record, kind="invented")),
    )
    assert {"memory_search", "memory_read", "memory_write", "memory_correct"} <= {
        item["name"] for item in tools["tools"]
    }
    assert data(empty)["matches"] == []
    original = data(new)["id"]
    assert data(repeat) == dict(id=original, created=False, status="current")
    assert data(ignored)["created"]
    assert bad["isError"]

    correction = dict(record, summary="Export in JSON", body="Export in JSON.")
    correction.pop("scope")
    restarted, cjk, full, corrected, stale, old_retry = run(
        db, call("memory_search", query="CATALOGUE", scope="project:demo", kind="constraint"),
        call("memory_search", query="目錄", scope="project:demo"),
        call("memory_read", id=original), call("memory_correct", id=original, **correction),
        call("memory_correct", id=original, **dict(correction, body="Something conflicting")),
        call("memory_write", **record),
    )
    assert [m["id"] for m in data(restarted)["matches"]] == [original]
    assert "body" not in data(restarted)["matches"][0]
    assert data(cjk)["matches"][0]["id"] == original
    assert "preview" in data(full)["body"]
    successor = data(corrected)["id"]
    assert stale["isError"]
    assert data(old_retry)["status"] == "superseded"
    current, history, retry, quote = run(
        db, call("memory_search", query="catalogue", scope="project:demo"),
        call("memory_search", scope="project:demo", include_history=True),
        call("memory_correct", id=original, **correction),
        call("memory_search", query='nonsense"fragment'),
    )
    assert [m["id"] for m in data(current)["matches"]] == [successor]
    assert {m["status"] for m in data(history)["matches"]} == {"current", "superseded"}
    assert data(retry)["created"] is False
    assert data(quote)["matches"] == []
    # A correction may omit optional tags without losing alternate index entries.
    without_tags = {key: value for key, value in correction.items() if key != "tags"}
    changed, retained = run(
        db, call("memory_correct", id=successor, **without_tags),
        call("memory_search", query="目錄", scope="project:demo"),
    )
    newest = data(changed)["id"]
    assert [m["id"] for m in data(retained)["matches"]] == [newest]
    cleared, = run(db, call("memory_correct", id=newest, **dict(without_tags, tags=[])))
    removed, = run(db, call("memory_read", id=data(cleared)["id"]))
    assert data(removed)["tags"] == []
    print("PASS: protocol, empty DB, categories, indexing, restart, source, history, and retries.")
