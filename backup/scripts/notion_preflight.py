#!/usr/bin/env python3
"""Pre-flight validation for Notion migration. Does not write anything."""
import json
import sys
import urllib.request
import urllib.error

CFG = json.load(open("raw/notion-config.json"))
TOKEN = CFG["token"]
PARENT_PAGE = CFG["parent_page_id"]
SOURCE_DB = CFG["source_db_id"]
VERSION = CFG["notion_version"]


def call(method, path, body=None):
    url = f"https://api.notion.com/v1{path}"
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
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


def section(title):
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)


# 1. Token check
section("1. Token check (GET /users/me)")
code, body = call("GET", "/users/me")
print(f"HTTP {code}")
if code == 200:
    print(f"  bot name      : {body.get('name')}")
    print(f"  workspace     : {body.get('bot', {}).get('workspace_name')}")
    print(f"  owner type    : {body.get('bot', {}).get('owner', {}).get('type')}")
else:
    print(f"  error: {body}")
    sys.exit(1)

# 2. Parent page check
section("2. Parent page (GET /pages/{parent_page_id})")
code, body = call("GET", f"/pages/{PARENT_PAGE}")
print(f"HTTP {code}")
if code == 200:
    title_prop = next(
        (p for p in body.get("properties", {}).values() if p.get("type") == "title"),
        None,
    )
    title = (
        "".join(t.get("plain_text", "") for t in title_prop.get("title", []))
        if title_prop
        else "(no title)"
    )
    print(f"  page title    : {title}")
    print(f"  page url      : {body.get('url')}")
    print(f"  archived      : {body.get('archived')}")
else:
    print(f"  error: {body}")
    sys.exit(1)

# 3. Source DB schema
section("3. Source DB schema (GET /databases/{source_db_id})")
code, body = call("GET", f"/databases/{SOURCE_DB}")
print(f"HTTP {code}")
if code == 200:
    db_title = "".join(t.get("plain_text", "") for t in body.get("title", []))
    print(f"  db title      : {db_title}")
    print(f"  db url        : {body.get('url')}")
    print(f"  property count: {len(body.get('properties', {}))}")
    print(f"\n  Properties:")
    for name, p in body.get("properties", {}).items():
        ptype = p.get("type")
        print(f"    - {name!r:40s}  type={ptype}")
else:
    print(f"  error: {body}")
    sys.exit(1)

# 4. Sample rows from source DB
section("4. Source DB sample (POST /databases/{id}/query, page_size=3)")
code, body = call("POST", f"/databases/{SOURCE_DB}/query", {"page_size": 3})
print(f"HTTP {code}")
if code == 200:
    results = body.get("results", [])
    print(f"  fetched       : {len(results)} rows")
    print(f"  has_more      : {body.get('has_more')}")
    for i, row in enumerate(results, 1):
        print(f"\n  --- Row {i} ---")
        print(f"  id            : {row.get('id')}")
        print(f"  url           : {row.get('url')}")
        print(f"  created       : {row.get('created_time')}")
        for pname, pval in row.get("properties", {}).items():
            t = pval.get("type")
            v = pval.get(t)
            preview = ""
            if t == "title" or t == "rich_text":
                preview = "".join(x.get("plain_text", "") for x in (v or []))
                preview = preview[:80] + ("…" if len(preview) > 80 else "")
            elif t == "select":
                preview = (v or {}).get("name", "")
            elif t == "multi_select":
                preview = ", ".join(x.get("name", "") for x in (v or []))
            elif t == "date":
                preview = (v or {}).get("start", "")
            elif t == "email" or t == "url" or t == "phone_number":
                preview = v or ""
            elif t == "number" or t == "checkbox":
                preview = str(v)
            elif t == "people":
                preview = ", ".join(p.get("name", "") for p in (v or []))
            else:
                preview = f"<{t}>"
            print(f"    {pname!r:40s}  ({t}) = {preview}")
else:
    print(f"  error: {body}")
    sys.exit(1)

# 5. Total row count (best-effort — no count API, so paginate cheap)
section("5. Source DB row count estimate (paginating, 100 per page)")
total, has_more, cursor = 0, True, None
pages = 0
while has_more and pages < 60:  # cap at 6000 to avoid runaway
    body_req = {"page_size": 100}
    if cursor:
        body_req["start_cursor"] = cursor
    code, body = call("POST", f"/databases/{SOURCE_DB}/query", body_req)
    if code != 200:
        print(f"  error on page {pages}: {body}")
        break
    total += len(body.get("results", []))
    has_more = body.get("has_more", False)
    cursor = body.get("next_cursor")
    pages += 1
print(f"  pages fetched : {pages}")
print(f"  total rows    : {total}{' (capped — more exist)' if has_more else ''}")

print("\nPre-flight OK. ✅" if code == 200 else "\nPre-flight FAILED ❌")
