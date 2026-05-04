#!/usr/bin/env python3
"""Fix the page hierarchy. Original error: created All Feature Request as
parent of Raw. Correct order (matching raw/all_feature_request/ filesystem):
Raw is parent, All Feature Request is child.

Steps:
1. Archive the wrongly-nested Raw + All Feature Request pages
2. Create Raw under User Request
3. Create All Feature Request under Raw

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
    print(f"  archived {label}  id={pid}")
    return True


def create_subpage(name, key, parent_id):
    if STATE.get("pages", {}).get(key):
        # Verify it still exists and isn't archived
        code, resp = call("GET", f"/pages/{STATE['pages'][key]}")
        if code == 200 and not resp.get("archived"):
            print(f"  [skip] {name}  id={STATE['pages'][key]}")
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
    print(f"  [new]  {name}  id={pid}")
    return pid


print("Step 1: Archive wrongly-nested pages")
# Order: archive child first, then parent (Notion handles either, but cleanest)
old_raw = STATE["pages"].pop("raw_page", None)
old_all_feat = STATE["pages"].pop("all_feature_request", None)
if old_raw:
    archive_page(old_raw, "Raw (old, wrongly nested under All Feature Request)")
if old_all_feat:
    archive_page(old_all_feat, "All Feature Request (old, direct under User Request)")
save_state()

print("\nStep 2: Create correct hierarchy")
new_raw = create_subpage("Raw", "raw_page", PARENT)
new_all_feat = create_subpage("All Feature Request", "all_feature_request", new_raw)

print("\n" + "=" * 70)
print("Hierarchy fixed")
print("=" * 70)
ws = "socialpilot"
print(f"\nUser Request")
print(f"└── Raw                    https://www.notion.so/{ws}/{new_raw.replace('-', '')}")
print(f"    └── All Feature Request  https://www.notion.so/{ws}/{new_all_feat.replace('-', '')}")
print(f"\nRaw Requests DB still parented to User Request — needs manual move:")
print(f"  https://www.notion.so/{ws}/{STATE['dbs']['raw_requests'].replace('-', '')}")
