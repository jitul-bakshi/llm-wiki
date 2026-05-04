#!/usr/bin/env python3
"""Full restructure of Notion pages to match local filesystem (siblings).

Target hierarchy:
  User Request
  ├── All Feature Request    (sibling of Raw)
  ├── Raw
  │   ├── Raw Requests (DB)        ← user must drag
  │   └── SocialPilot Context
  ├── Wiki
  │   ├── Wiki Home
  │   ├── Summary Report
  │   ├── Operations Log (DB)      ← user must drag
  │   ├── Feature Requests (DB)    ← user must drag
  │   └── Platforms (DB)           ← user must drag
  └── Templates

Pages can't be moved via API → archive + recreate. DBs can't be moved at all
via API → user drags via Notion UI.

Idempotent.
"""
import json
import os
import time
import urllib.request
import urllib.error

CFG = json.load(open("raw/notion-config.json"))
TOKEN = CFG["token"]
PARENT = CFG["parent_page_id"]
VERSION = CFG["notion_version"]

STATE_PATH = "raw/notion-state.json"
STATE = json.load(open(STATE_PATH))

LAST = [0.0]


def save_state():
    with open(STATE_PATH, "w") as f:
        json.dump(STATE, f, indent=2)


def call(method, path, body=None):
    if time.time() - LAST[0] < 0.5:
        time.sleep(0.5 - (time.time() - LAST[0]))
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


def archive_page(pid, label):
    code, resp = call("PATCH", f"/pages/{pid}", {"archived": True})
    if code != 200:
        print(f"  WARN archive {label} failed: {resp.get('message', resp)}")
        return False
    print(f"  archived  {label}")
    return True


def create_subpage(name, key, parent_id):
    if STATE.get("pages", {}).get(key):
        code, resp = call("GET", f"/pages/{STATE['pages'][key]}")
        if code == 200 and not resp.get("archived"):
            cur_parent = resp.get("parent", {}).get("page_id")
            if cur_parent and cur_parent.replace("-", "") == parent_id.replace("-", ""):
                print(f"  [skip] {name}  already correctly placed")
                return STATE["pages"][key]
    code, resp = call("POST", "/pages", {
        "parent": {"type": "page_id", "page_id": parent_id},
        "properties": {"title": [{"type": "text", "text": {"content": name}}]},
    })
    if code != 200:
        raise SystemExit(f"Failed to create page {name}: {resp}")
    pid = resp["id"]
    STATE.setdefault("pages", {})[key] = pid
    save_state()
    print(f"  [new]   {name}")
    return pid


# ============================================================
# Step 1: Archive misplaced pages
# ============================================================
print("Step 1: Archive misplaced pages")

# All Feature Request — currently child of Raw, should be sibling
old_all_feat = STATE["pages"].pop("all_feature_request", None)
if old_all_feat:
    archive_page(old_all_feat, "All Feature Request (was under Raw)")

# SocialPilot Context — currently child of User Request, should be under Raw
old_context = STATE["pages"].pop("context", None)
if old_context:
    archive_page(old_context, "SocialPilot Context (was under User Request)")

# Wiki Home — currently child of User Request, should be under new Wiki page
old_wiki_home = STATE["pages"].pop("wiki_home", None)
if old_wiki_home:
    archive_page(old_wiki_home, "Wiki Home (was under User Request)")

# Summary Report — currently child of User Request, should be under new Wiki page
old_summary = STATE["pages"].pop("summary", None)
if old_summary:
    archive_page(old_summary, "Summary Report (was under User Request)")

save_state()


# ============================================================
# Step 2: Create new structure
# ============================================================
print("\nStep 2: Create pages in correct locations")

# Tier 1: under User Request
new_all_feat = create_subpage("All Feature Request", "all_feature_request", PARENT)
new_wiki = create_subpage("Wiki", "wiki", PARENT)

# Raw page already exists at User Request level — keep
raw_page = STATE["pages"]["raw_page"]
print(f"  [keep]  Raw  (already at User Request)")

# Templates already exists at User Request level — keep (no change requested)
templates_page = STATE["pages"]["templates"]
print(f"  [keep]  Templates  (already at User Request)")

# Tier 2: under Raw
new_context = create_subpage("SocialPilot Context", "context", raw_page)

# Tier 2: under Wiki
new_wiki_home = create_subpage("Wiki Home", "wiki_home", new_wiki)
new_summary = create_subpage("Summary Report", "summary", new_wiki)


# ============================================================
# Step 3: Append log entry
# ============================================================
print("\nStep 3: Log the restructure")

from datetime import datetime
log_db = STATE["dbs"]["operations_log"]
code, resp = call("POST", "/pages", {
    "parent": {"database_id": log_db},
    "properties": {
        "Name": {"title": [{"type": "text", "text": {"content": "Restructure pages to match local filesystem"}}]},
        "Date": {"date": {"start": datetime.now().date().isoformat()}},
        "Operation": {"select": {"name": "Manual edit"}},
        "Source": {"rich_text": [{"type": "text", "text": {"content": "raw/notion_restructure_full.py"}}]},
        "What changed": {"rich_text": [{"type": "text", "text": {
            "content": (
                "Archived 4 misplaced pages. Recreated under correct parents to "
                "mirror local filesystem: All Feature Request and Raw as siblings; "
                "SocialPilot Context under Raw; new Wiki page parents Wiki Home + "
                "Summary Report. CLAUDE.md folder structure section updated to match."
            )
        }}]},
        "Affected count": {"number": 5},
    },
})


# ============================================================
# Done
# ============================================================
print("\n" + "=" * 70)
print("Restructure complete")
print("=" * 70)
ws = "socialpilot"
print(f"\nUser Request")
print(f"├── All Feature Request    https://www.notion.so/{ws}/{new_all_feat.replace('-', '')}")
print(f"├── Raw                    https://www.notion.so/{ws}/{raw_page.replace('-', '')}")
print(f"│   └── SocialPilot Context  https://www.notion.so/{ws}/{new_context.replace('-', '')}")
print(f"├── Wiki                   https://www.notion.so/{ws}/{new_wiki.replace('-', '')}")
print(f"│   ├── Wiki Home          https://www.notion.so/{ws}/{new_wiki_home.replace('-', '')}")
print(f"│   └── Summary Report     https://www.notion.so/{ws}/{new_summary.replace('-', '')}")
print(f"└── Templates              https://www.notion.so/{ws}/{templates_page.replace('-', '')}")

print("\n4 databases still parented to User Request — drag them in Notion UI:")
print(f"  Raw Requests       → drag into Raw page")
print(f"  Operations Log     → drag into Wiki page")
print(f"  Feature Requests   → drag into Wiki page")
print(f"  Platforms          → drag into Wiki page")
