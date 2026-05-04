#!/usr/bin/env python3
"""Phase 1: Build empty Notion schema + mirror first 100 source rows.

Idempotent. State written to raw/notion-state.json. Re-running picks up
where it left off.
"""
import json
import os
import time
import urllib.request
import urllib.error
from datetime import datetime

CFG = json.load(open("raw/notion-config.json"))
TOKEN = CFG["token"]
PARENT = CFG["parent_page_id"]
SOURCE_DB = CFG["source_db_id"]
VERSION = CFG["notion_version"]

STATE_PATH = "raw/notion-state.json"
STATE = json.load(open(STATE_PATH)) if os.path.exists(STATE_PATH) else {}

LAST_CALL = [0.0]
MIN_INTERVAL = 0.5  # 2 req/sec


def save_state():
    with open(STATE_PATH, "w") as f:
        json.dump(STATE, f, indent=2)


def call(method, path, body=None):
    elapsed = time.time() - LAST_CALL[0]
    if elapsed < MIN_INTERVAL:
        time.sleep(MIN_INTERVAL - elapsed)
    LAST_CALL[0] = time.time()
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


def text_of(prop):
    if not prop:
        return ""
    t = prop.get("type")
    if t in ("title", "rich_text"):
        return "".join(x.get("plain_text", "") for x in (prop.get(t) or []))
    return ""


def parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        pass
    for fmt in ("%Y-%m-%d %I:%M:%S %p", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


# ============================================================
# Phase A: Create databases
# ============================================================
print("=" * 70)
print("Phase A: Create databases")
print("=" * 70)


def create_db(name, key, properties):
    if STATE.get("dbs", {}).get(key):
        print(f"  [skip] {name}  id={STATE['dbs'][key]}")
        return STATE["dbs"][key]
    body = {
        "parent": {"type": "page_id", "page_id": PARENT},
        "title": [{"type": "text", "text": {"content": name}}],
        "is_inline": True,
        "properties": properties,
    }
    code, resp = call("POST", "/databases", body)
    if code != 200:
        raise SystemExit(f"Failed to create DB {name}: {resp}")
    dbid = resp["id"]
    STATE.setdefault("dbs", {})[key] = dbid
    save_state()
    print(f"  [new]  {name}  id={dbid}")
    return dbid


raw_db = create_db("Raw Requests", "raw_requests", {
    "Name": {"title": {}},
    "Email": {"email": {}},
    "Plan": {"rich_text": {}},
    "Body": {"rich_text": {}},
    "Date": {"date": {}},
    "Source channel": {"rich_text": {}},
    "Source URL": {"url": {}},
    "Source ID": {"rich_text": {}},
    "Status": {"select": {"options": [
        {"name": "Unique", "color": "green"},
        {"name": "Duplicate", "color": "orange"},
        {"name": "Skipped", "color": "gray"},
    ]}},
    "Processed": {"checkbox": {}},
    "Original Category": {"multi_select": {}},
    "Original Sub-category": {"multi_select": {}},
})

feat_db = create_db("Feature Requests", "feature_requests", {
    "Name": {"title": {}},
    "Type": {"select": {"options": [
        {"name": "Feature", "color": "blue"},
        {"name": "Sub-feature", "color": "purple"},
        {"name": "Request", "color": "default"},
    ]}},
    "Status": {"select": {"options": [
        {"name": "New", "color": "default"},
        {"name": "Triaged", "color": "yellow"},
        {"name": "Planned", "color": "blue"},
        {"name": "In Progress", "color": "orange"},
        {"name": "Shipped", "color": "green"},
        {"name": "Won't Do", "color": "red"},
    ]}},
    "Priority": {"select": {"options": [
        {"name": "Low", "color": "gray"},
        {"name": "Medium", "color": "yellow"},
        {"name": "High", "color": "red"},
    ]}},
    "Summary": {"rich_text": {}},
})

plat_db = create_db("Platforms", "platforms", {
    "Name": {"title": {}},
    "Type": {"select": {"options": [
        {"name": "Platform", "color": "blue"},
        {"name": "Platform-Request", "color": "default"},
    ]}},
})

log_db = create_db("Operations Log", "operations_log", {
    "Name": {"title": {}},
    "Date": {"date": {}},
    "Operation": {"select": {"options": [
        {"name": "Schema build", "color": "blue"},
        {"name": "Mirror", "color": "purple"},
        {"name": "Dedup", "color": "yellow"},
        {"name": "Classify", "color": "orange"},
        {"name": "Summary", "color": "green"},
        {"name": "Manual edit", "color": "gray"},
    ]}},
    "Source": {"rich_text": {}},
    "What changed": {"rich_text": {}},
    "Affected count": {"number": {}},
})


# ============================================================
# Phase B: Supporting pages
# ============================================================
print()
print("=" * 70)
print("Phase B: Create supporting pages")
print("=" * 70)


def create_page(name, key):
    if STATE.get("pages", {}).get(key):
        print(f"  [skip] page {name}  id={STATE['pages'][key]}")
        return STATE["pages"][key]
    body = {
        "parent": {"type": "page_id", "page_id": PARENT},
        "properties": {"title": [{"type": "text", "text": {"content": name}}]},
    }
    code, resp = call("POST", "/pages", body)
    if code != 200:
        raise SystemExit(f"Failed to create page {name}: {resp}")
    pid = resp["id"]
    STATE.setdefault("pages", {})[key] = pid
    save_state()
    print(f"  [new]  page {name}  id={pid}")
    return pid


create_page("Wiki Home", "wiki_home")
create_page("SocialPilot Context", "context")
create_page("Summary Report", "summary")
create_page("Templates", "templates")


# ============================================================
# Phase C: Cross-DB relations
# ============================================================
print()
print("=" * 70)
print("Phase C: Add cross-DB relations")
print("=" * 70)


def add_relation(db_id, prop_name, target_db_id, key, dual=True):
    if STATE.get("relations", {}).get(key):
        print(f"  [skip] {prop_name} on db {db_id[:8]}")
        return
    rel = {"database_id": target_db_id}
    if dual:
        rel["type"] = "dual_property"
        rel["dual_property"] = {}
    else:
        rel["type"] = "single_property"
        rel["single_property"] = {}
    body = {"properties": {prop_name: {"relation": rel}}}
    code, resp = call("PATCH", f"/databases/{db_id}", body)
    if code != 200:
        raise SystemExit(f"Failed to add relation {prop_name}: {resp}")
    STATE.setdefault("relations", {})[key] = True
    save_state()
    print(f"  [new]  {prop_name} on db {db_id[:8]} -> {target_db_id[:8]}")


add_relation(raw_db, "Linked request", feat_db, "raw_to_feat", dual=True)
add_relation(raw_db, "Duplicate of", raw_db, "raw_to_raw_self", dual=False)
add_relation(feat_db, "Platforms", plat_db, "feat_to_plat", dual=True)


# ============================================================
# Phase D: Mirror first 100 source rows
# ============================================================
print()
print("=" * 70)
print("Phase D: Mirror first 100 source rows")
print("=" * 70)

if STATE.get("mirror_100_done"):
    print("  [skip] mirror_100 already done")
else:
    code, resp = call("POST", f"/databases/{SOURCE_DB}/query", {
        "page_size": 100,
        "sorts": [{"timestamp": "created_time", "direction": "ascending"}],
    })
    if code != 200:
        raise SystemExit(f"Failed to query source: {resp}")
    rows = resp["results"]
    print(f"  fetched {len(rows)} source rows")

    mirrored = STATE.setdefault("mirrored_source_ids", [])
    errors = []

    for i, row in enumerate(rows, 1):
        if row["id"] in mirrored:
            continue
        props = row["properties"]

        title = text_of(props.get("What is your feature request?"))
        body_text = text_of(props.get("Describe the problem your are trying to solve"))
        if not title.strip():
            title = (body_text[:80] + "...") if len(body_text) > 80 else body_text
            if not title.strip():
                title = f"(empty source row {row['id'][:8]})"

        email = (props.get("Email") or {}).get("email")
        plan = text_of(props.get("Plan name"))
        date_str = text_of(props.get("Conversion Date"))
        source_channel = text_of(props.get("Source"))
        category = [{"name": x["name"]} for x in (props.get("Category") or {}).get("multi_select", [])]
        sub_category = [{"name": x["name"]} for x in (props.get("Sub-category") or {}).get("multi_select", [])]

        new_props = {
            "Name": {"title": [{"type": "text", "text": {"content": title[:2000]}}]},
            "Source URL": {"url": row["url"]},
            "Source ID": {"rich_text": [{"type": "text", "text": {"content": row["id"]}}]},
            "Processed": {"checkbox": False},
        }
        if body_text:
            new_props["Body"] = {"rich_text": [{"type": "text", "text": {"content": body_text[:2000]}}]}
        if email:
            new_props["Email"] = {"email": email}
        if plan:
            new_props["Plan"] = {"rich_text": [{"type": "text", "text": {"content": plan[:2000]}}]}
        if source_channel:
            new_props["Source channel"] = {"rich_text": [{"type": "text", "text": {"content": source_channel[:2000]}}]}
        parsed = parse_date(date_str)
        if parsed:
            new_props["Date"] = {"date": {"start": parsed.date().isoformat()}}
        if category:
            new_props["Original Category"] = {"multi_select": category}
        if sub_category:
            new_props["Original Sub-category"] = {"multi_select": sub_category}

        code, resp = call("POST", "/pages", {
            "parent": {"database_id": raw_db},
            "properties": new_props,
        })
        if code != 200:
            errors.append((row["id"], resp))
            print(f"  [{i:3d}/100] ERR  {row['id'][:8]}  -> {resp.get('message', resp)[:80]}")
            continue
        mirrored.append(row["id"])
        if i % 10 == 0:
            save_state()
            print(f"  [{i:3d}/100] mirrored")

    save_state()
    if not errors:
        STATE["mirror_100_done"] = True
        save_state()
    else:
        print(f"  ⚠️  {len(errors)} errors — mirror_100_done NOT set")


# ============================================================
# Phase E: Log entry
# ============================================================
print()
print("=" * 70)
print("Phase E: Append Operations Log entry")
print("=" * 70)

code, resp = call("POST", "/pages", {
    "parent": {"database_id": log_db},
    "properties": {
        "Name": {"title": [{"type": "text", "text": {"content": "Phase 1 — Schema build + mirror 100"}}]},
        "Date": {"date": {"start": datetime.now().date().isoformat()}},
        "Operation": {"select": {"name": "Schema build"}},
        "Source": {"rich_text": [{"type": "text", "text": {"content": "raw/notion_build_phase1.py"}}]},
        "What changed": {"rich_text": [{"type": "text", "text": {
            "content": (
                "Created 4 DBs (Raw Requests, Feature Requests, Platforms, Operations Log) + "
                "4 pages (Wiki Home, SocialPilot Context, Summary Report, Templates). "
                "Added cross-DB relations. Mirrored first 100 source rows by created_time ASC "
                "with Processed=false, Status=null."
            )
        }}]},
        "Affected count": {"number": len(STATE.get("mirrored_source_ids", []))},
    },
})
if code == 200:
    print(f"  log entry created  id={resp['id']}")


# ============================================================
# Done
# ============================================================
print()
print("=" * 70)
print("Phase 1 complete")
print("=" * 70)
ws = "socialpilot"
print("\nDatabases:")
for k, v in STATE.get("dbs", {}).items():
    print(f"  {k:20s} https://www.notion.so/{ws}/{v.replace('-', '')}")
print("\nPages:")
for k, v in STATE.get("pages", {}).items():
    print(f"  {k:20s} https://www.notion.so/{ws}/{v.replace('-', '')}")
print(f"\nMirrored: {len(STATE.get('mirrored_source_ids', []))}/100")
print(f"State:    {STATE_PATH}")
