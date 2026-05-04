#!/usr/bin/env python3
"""Create All Feature Request → Raw page hierarchy under User Request parent.

After running, the user manually moves the Raw Requests DB into the Raw page
using Notion UI (... menu → Move to → Raw).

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


def create_subpage(name, key, parent_page_id):
    if STATE.get("pages", {}).get(key):
        print(f"  [skip] {name}  id={STATE['pages'][key]}")
        return STATE["pages"][key]
    code, resp = call("POST", "/pages", {
        "parent": {"type": "page_id", "page_id": parent_page_id},
        "properties": {"title": [{"type": "text", "text": {"content": name}}]},
    })
    if code != 200:
        raise SystemExit(f"Failed to create page {name}: {resp}")
    pid = resp["id"]
    STATE.setdefault("pages", {})[key] = pid
    save_state()
    print(f"  [new]  {name}  id={pid}")
    return pid


print("Creating page hierarchy under User Request")
all_feat = create_subpage("All Feature Request", "all_feature_request", PARENT)
raw_page = create_subpage("Raw", "raw_page", all_feat)

print()
print("=" * 70)
print("Done — page hierarchy ready")
print("=" * 70)
ws = "socialpilot"
print(f"\nAll Feature Request: https://www.notion.so/{ws}/{all_feat.replace('-', '')}")
print(f"Raw:                 https://www.notion.so/{ws}/{raw_page.replace('-', '')}")
print(f"\nRaw Requests DB (currently parented to User Request):")
print(f"  https://www.notion.so/{ws}/{STATE['dbs']['raw_requests'].replace('-', '')}")
