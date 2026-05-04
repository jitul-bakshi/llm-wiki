#!/usr/bin/env python3
"""Walk the User Request page tree and report the complete schema:
- Every child page (recursive)
- Every database (with full property schema)
- Row counts per database
"""
import json
import time
import urllib.request
import urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = json.load(open(HERE / "notion-config.json"))
TOKEN = CFG["token"]
PARENT = CFG["parent_page_id"]
VERSION = CFG["notion_version"]

LAST = [0.0]
visited_dbs = set()


def call(method, path, body=None):
    if time.time() - LAST[0] < 0.4:
        time.sleep(0.4 - (time.time() - LAST[0]))
    LAST[0] = time.time()
    url = f"https://api.notion.com/v1{path}"
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Notion-Version": VERSION,
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def page_title(page_id):
    code, resp = call("GET", f"/pages/{page_id}")
    if code != 200:
        return f"<unreadable {page_id[:8]}>"
    for p in resp.get("properties", {}).values():
        if p.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in p.get("title", []))
    return "<no title>"


def db_info(db_id):
    code, resp = call("GET", f"/databases/{db_id}")
    if code != 200:
        return None
    title = "".join(t.get("plain_text", "") for t in resp.get("title", []))
    return {
        "id": db_id,
        "title": title,
        "properties": resp.get("properties", {}),
        "parent": resp.get("parent", {}),
    }


def db_row_count(db_id):
    total = 0
    cursor = None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        code, resp = call("POST", f"/databases/{db_id}/query", body)
        if code != 200:
            return -1
        total += len(resp.get("results", []))
        if not resp.get("has_more"):
            break
        cursor = resp.get("next_cursor")
    return total


def list_children(block_id):
    children = []
    cursor = None
    while True:
        path = f"/blocks/{block_id}/children?page_size=100"
        if cursor:
            path += f"&start_cursor={cursor}"
        code, resp = call("GET", path)
        if code != 200:
            return children
        children.extend(resp.get("results", []))
        if not resp.get("has_more"):
            break
        cursor = resp.get("next_cursor")
    return children


def walk(block_id, depth=0, label=None):
    indent = "│  " * depth
    if label:
        print(f"{indent}├─ {label}")
    children = list_children(block_id)
    page_kids = [c for c in children if c.get("type") == "child_page"]
    db_kids = [c for c in children if c.get("type") == "child_database"]

    for c in db_kids:
        title = c.get("child_database", {}).get("title", "(unnamed)")
        info = db_info(c["id"])
        if info is None:
            print(f"{indent}│  ├─ [DB] {title}  (cannot read)")
            continue
        rows = db_row_count(c["id"])
        parent = info["parent"]
        parent_kind = parent.get("type", "?")
        parent_id = parent.get(parent_kind, "?")
        print(f"{indent}│  ├─ [DB] {title}")
        print(f"{indent}│  │     id: {c['id']}")
        print(f"{indent}│  │     parent: {parent_kind}={parent_id}")
        print(f"{indent}│  │     rows: {rows}")
        print(f"{indent}│  │     properties ({len(info['properties'])}):")
        for pname, p in info["properties"].items():
            t = p.get("type")
            extra = ""
            if t == "select":
                opts = [o["name"] for o in p.get("select", {}).get("options", [])]
                extra = f"  options=[{', '.join(opts)}]"
            elif t == "relation":
                rel = p.get("relation", {})
                target = rel.get("database_id", "?")
                rtype = rel.get("type", "?")
                extra = f"  -> db={target[:8]} type={rtype}"
            elif t == "rollup":
                ru = p.get("rollup", {})
                extra = f"  rollup_prop={ru.get('rollup_property_name')} via={ru.get('relation_property_name')} fn={ru.get('function')}"
            elif t == "formula":
                extra = f"  expr={p.get('formula', {}).get('expression', '')[:60]}"
            print(f"{indent}│  │       - {pname!r:35s} ({t}){extra}")
        visited_dbs.add(c["id"])

    for c in page_kids:
        title = c.get("child_page", {}).get("title", "(unnamed)")
        print(f"{indent}│  ├─ [page] {title}  ({c['id']})")
        walk(c["id"], depth + 1)


# Start
print("=" * 80)
print("User Request — full tree")
print("=" * 80)
print(f"Root page id: {PARENT}")
walk(PARENT)

print()
print("=" * 80)
print(f"DBs visited: {len(visited_dbs)}")
print("=" * 80)
