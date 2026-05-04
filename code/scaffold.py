#!/usr/bin/env python3
"""Stage 1 scaffold for the Notion feature-request system.

Idempotent. Safe to re-run. Operations:
  1. Add `Processed date` (date) property to DB: All feature Request
  2. Write the SocialPilot product context into the SocialPilot Context page
     (one-time pull from backup; never touched again after this run)
  3. Create Index + Summary child pages under Wiki/Feature Request Database
  4. Create Index + Summary child pages under Wiki/Platform Request
  5. Archive stale Wiki Home + Summary Report pages
  6. Append a row to DB: Operations Log
  7. Refresh code/notion-state.json with current page IDs
"""
import json
import time
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

CFG = json.load(open(HERE / "notion-config.json"))
STATE_PATH = HERE / "notion-state.json"
STATE = json.load(open(STATE_PATH))

CONTEXT_FILE = ROOT / "backup" / "local-data" / "socialpilot-feature-context.md"

TOKEN = CFG["token"]
PARENT = CFG["parent_page_id"]
VERSION = CFG["notion_version"]

LAST = [0.0]


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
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


def list_children(block_id):
    children, cursor = [], None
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


def page_title(page):
    if page.get("type") == "child_page":
        return page.get("child_page", {}).get("title", "")
    code, resp = call("GET", f"/pages/{page['id']}")
    if code != 200:
        return ""
    for p in resp.get("properties", {}).values():
        if p.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in p.get("title", []))
    return ""


def find_child_page(parent_id, title):
    """Return the id of a child page with the given title, or None."""
    for c in list_children(parent_id):
        if c.get("type") != "child_page":
            continue
        if c.get("child_page", {}).get("title") == title:
            return c["id"]
    return None


def save_state():
    with open(STATE_PATH, "w") as f:
        json.dump(STATE, f, indent=2)


# ---------------------------------------------------------------------------
# Markdown → Notion blocks
# ---------------------------------------------------------------------------
def parse_inline(text):
    """Split on ** to handle **bold**; anything else is plain text."""
    parts = []
    for i, seg in enumerate(text.split("**")):
        if not seg:
            continue
        bold = (i % 2 == 1)
        rt = {"type": "text", "text": {"content": seg}}
        if bold:
            rt["annotations"] = {"bold": True}
        parts.append(rt)
    return parts


def md_to_blocks(md):
    blocks = []
    for raw in md.splitlines():
        line = raw.rstrip()
        if not line:
            continue
        if line == "---":
            blocks.append({"object": "block", "type": "divider", "divider": {}})
        elif line.startswith("### "):
            blocks.append({"object": "block", "type": "heading_3",
                           "heading_3": {"rich_text": parse_inline(line[4:])}})
        elif line.startswith("## "):
            blocks.append({"object": "block", "type": "heading_2",
                           "heading_2": {"rich_text": parse_inline(line[3:])}})
        elif line.startswith("# "):
            blocks.append({"object": "block", "type": "heading_1",
                           "heading_1": {"rich_text": parse_inline(line[2:])}})
        elif line.startswith("- "):
            blocks.append({"object": "block", "type": "bulleted_list_item",
                           "bulleted_list_item": {"rich_text": parse_inline(line[2:])}})
        else:
            blocks.append({"object": "block", "type": "paragraph",
                           "paragraph": {"rich_text": parse_inline(line)}})
    return blocks


def append_blocks(page_id, blocks):
    for i in range(0, len(blocks), 100):
        chunk = blocks[i:i + 100]
        code, resp = call("PATCH", f"/blocks/{page_id}/children",
                          {"children": chunk})
        if code != 200:
            raise SystemExit(f"append_blocks failed: {resp}")


# ---------------------------------------------------------------------------
# Operations
# ---------------------------------------------------------------------------
def discover_page_ids():
    """Walk the User Request tree and find all the page IDs we'll need."""
    found = {}
    for c in list_children(PARENT):
        if c.get("type") != "child_page":
            continue
        title = c.get("child_page", {}).get("title", "")
        pid = c["id"]
        if title == "Raw":
            found["raw_page"] = pid
        elif title == "All Feature Request (trial)":
            found["all_feature_request"] = pid
        elif title == "Templates":
            found["templates"] = pid
        elif title == "Wiki":
            found["wiki"] = pid

    # Children inside Raw → SocialPilot Context
    if "raw_page" in found:
        for c in list_children(found["raw_page"]):
            if c.get("type") == "child_page" and \
               c.get("child_page", {}).get("title") == "SocialPilot Context":
                found["context"] = c["id"]

    # Children inside Wiki
    if "wiki" in found:
        for c in list_children(found["wiki"]):
            if c.get("type") != "child_page":
                continue
            t = c.get("child_page", {}).get("title", "")
            if t == "Wiki Home":
                found["wiki_home"] = c["id"]
            elif t == "Summary Report":
                found["summary_report"] = c["id"]
            elif t == "Feature Request Database":
                found["feature_request_database"] = c["id"]
            elif t == "Platform Request":
                found["platform_request"] = c["id"]

    return found


def ensure_processed_date_property():
    """Add `Processed date` property to All feature Request DB if missing."""
    db_id = STATE["dbs"]["raw_requests"]
    code, resp = call("GET", f"/databases/{db_id}")
    if code != 200:
        raise SystemExit(f"Cannot read DB: {resp}")
    if "Processed date" in resp.get("properties", {}):
        print("  [skip]  Processed date property already exists")
        return
    code, resp = call("PATCH", f"/databases/{db_id}",
                      {"properties": {"Processed date": {"date": {}}}})
    if code != 200:
        raise SystemExit(f"Add Processed date failed: {resp}")
    print("  [new]   Processed date property added")


def populate_socialpilot_context(context_page_id):
    """Append product context to the SocialPilot Context page (once)."""
    existing = list_children(context_page_id)
    if existing:
        print(f"  [skip]  SocialPilot Context already has {len(existing)} block(s)")
        return
    md = CONTEXT_FILE.read_text()
    blocks = md_to_blocks(md)
    append_blocks(context_page_id, blocks)
    print(f"  [new]   SocialPilot Context — wrote {len(blocks)} block(s)")


def create_subpage(parent_id, title, body_text):
    """Create a child page under parent_id with a one-line body. Idempotent."""
    existing = find_child_page(parent_id, title)
    if existing:
        print(f"  [skip]  {title}  (already exists)")
        return existing
    body = {
        "parent": {"type": "page_id", "page_id": parent_id},
        "properties": {"title": [{"type": "text", "text": {"content": title}}]},
        "children": [{
            "object": "block", "type": "paragraph",
            "paragraph": {"rich_text": [{"type": "text",
                                         "text": {"content": body_text}}]},
        }],
    }
    code, resp = call("POST", "/pages", body)
    if code != 200:
        raise SystemExit(f"Create page {title} failed: {resp}")
    print(f"  [new]   {title}")
    return resp["id"]


def archive_page(page_id, label):
    code, resp = call("GET", f"/pages/{page_id}")
    if code != 200:
        print(f"  [skip]  {label}  (cannot read)")
        return
    if resp.get("archived"):
        print(f"  [skip]  {label}  (already archived)")
        return
    code, resp = call("PATCH", f"/pages/{page_id}", {"archived": True})
    if code != 200:
        print(f"  WARN    archive {label} failed: {resp}")
        return
    print(f"  [done]  archived {label}")


def log_operation(affected_count):
    log_db = STATE["dbs"]["operations_log"]
    body = {
        "parent": {"database_id": log_db},
        "properties": {
            "Name": {"title": [{"type": "text",
                                "text": {"content": "Stage 1 scaffold"}}]},
            "Date": {"date": {"start": datetime.now().date().isoformat()}},
            "Operation": {"select": {"name": "Schema build"}},
            "Source": {"rich_text": [{"type": "text",
                                       "text": {"content": "code/scaffold.py"}}]},
            "What changed": {"rich_text": [{"type": "text", "text": {
                "content": (
                    "Added Processed date property to All feature Request DB. "
                    "Populated SocialPilot Context page from one-time pull. "
                    "Created Index + Summary child pages under Wiki/Feature "
                    "Request Database and Wiki/Platform Request. Archived "
                    "stale Wiki Home and Summary Report pages."
                )}}]},
            "Affected count": {"number": affected_count},
        },
    }
    code, resp = call("POST", "/pages", body)
    if code != 200:
        print(f"  WARN    log entry failed: {resp}")
    else:
        print("  [done]  logged to Operations Log")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    print("Stage 1: scaffold the Notion structure")
    print("=" * 60)

    print("\nDiscovering current page IDs from Notion tree...")
    found = discover_page_ids()
    for k, v in found.items():
        print(f"  {k:30s} {v}")
    STATE.setdefault("pages", {}).update(found)
    save_state()

    print("\nStep 1: Add Processed date property")
    ensure_processed_date_property()

    print("\nStep 2: Populate SocialPilot Context page")
    if "context" not in found:
        raise SystemExit("SocialPilot Context page not found under Raw")
    populate_socialpilot_context(found["context"])

    print("\nStep 3: Create Index + Summary under Wiki/Feature Request Database")
    if "feature_request_database" not in found:
        raise SystemExit("Wiki/Feature Request Database page not found")
    fr_idx = create_subpage(found["feature_request_database"], "Index",
                            "Ranked list of feature requests. Generated by summary.py.")
    fr_sum = create_subpage(found["feature_request_database"], "Summary",
                            "PM-facing summary report. Generated by summary.py.")
    STATE["pages"]["feature_request_db_index"] = fr_idx
    STATE["pages"]["feature_request_db_summary"] = fr_sum

    print("\nStep 4: Create Index + Summary under Wiki/Platform Request")
    if "platform_request" not in found:
        raise SystemExit("Wiki/Platform Request page not found")
    pl_idx = create_subpage(found["platform_request"], "Index",
                            "Ranked list of platform requests. Generated by summary.py.")
    pl_sum = create_subpage(found["platform_request"], "Summary",
                            "PM-facing platform summary. Generated by summary.py.")
    STATE["pages"]["platform_request_index"] = pl_idx
    STATE["pages"]["platform_request_summary"] = pl_sum
    save_state()

    print("\nStep 5: Archive stale Wiki Home + Summary Report")
    if "wiki_home" in found:
        archive_page(found["wiki_home"], "Wiki Home")
    else:
        print("  [skip]  Wiki Home not found (already gone?)")
    if "summary_report" in found:
        archive_page(found["summary_report"], "Summary Report")
    else:
        print("  [skip]  Summary Report not found")

    print("\nStep 6: Log to Operations Log")
    log_operation(affected_count=8)

    print("\n" + "=" * 60)
    print("Stage 1 complete")
    save_state()


if __name__ == "__main__":
    main()
