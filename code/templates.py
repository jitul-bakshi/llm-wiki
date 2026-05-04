#!/usr/bin/env python3
"""Write the 5 template definitions as sub-pages of the Templates page.

The classify and summary pipelines use these template specs as the source
of truth for what each new row's page body must contain.

Idempotent: if a sub-page with the matching title already exists, its
content is wiped and re-written. No duplicate sub-pages are ever created.
"""
import json
import re
import time
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = json.load(open(HERE / "notion-config.json"))
STATE = json.load(open(HERE / "notion-state.json"))

TOKEN = CFG["token"]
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
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        raw = e.read().decode().strip()
        if not raw:
            return e.code, {}
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"_raw": raw}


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


def find_child_page(parent_id, title):
    for c in list_children(parent_id):
        if c.get("type") == "child_page" and \
           c.get("child_page", {}).get("title") == title:
            return c["id"]
    return None


def delete_block(block_id):
    code, _ = call("DELETE", f"/blocks/{block_id}")
    return code == 200


def append_blocks(page_id, blocks):
    for i in range(0, len(blocks), 100):
        chunk = blocks[i:i + 100]
        code, resp = call("PATCH", f"/blocks/{page_id}/children",
                          {"children": chunk})
        if code != 200:
            raise SystemExit(f"append_blocks failed: {resp}")


# ---------------------------------------------------------------------------
# Markdown → Notion blocks
# ---------------------------------------------------------------------------
NUMBERED_RE = re.compile(r"^(\d+)\.\s+(.*)$")


def parse_inline(text):
    """Split on **bold** delimiters."""
    parts = []
    for i, seg in enumerate(text.split("**")):
        if not seg:
            continue
        rt = {"type": "text", "text": {"content": seg}}
        if i % 2 == 1:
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
            m = NUMBERED_RE.match(line)
            if m:
                blocks.append({"object": "block", "type": "numbered_list_item",
                               "numbered_list_item": {"rich_text": parse_inline(m.group(2))}})
            else:
                blocks.append({"object": "block", "type": "paragraph",
                               "paragraph": {"rich_text": parse_inline(line)}})
    return blocks


# ---------------------------------------------------------------------------
# Template content
# ---------------------------------------------------------------------------
GRANULAR_REQUEST = """# Granular Request template

A Granular Request row is the aggregate page for one user-facing capability. Many Raw rows can demand the same capability — its page lists every demander with full context (verbatim title, body, email, plan, date, link to source).

**Database**: DB: Features
**Type value**: Granular Request
**Parent item**: the Sub-feature row this capability rolls up to

## Properties

- **Name** — Short capability name. Not the verbatim user title. Example: "Bulk schedule TikTok posts"
- **Summary** — One-sentence synthesis of the shared user need
- **Type** — Granular Request
- **Parent item** — The Sub-feature row this rolls up to
- **Status** — New at creation; updated by PM during review
- **Priority** — Unset until reviewed
- **Demanded by** — Auto-populated. Every Raw row whose Granular Request relation points here
- **Demand count** — Auto rollup of Demanded by

## Page body

The page body is regenerated every time classify or summary runs. Never hand-edit; manual edits will be overwritten.

In order, the body must contain:

1. H1 — the capability name (same as Name)
2. Paragraph — the Summary, repeated as a one-line lead
3. H2 — "Underlying platform requests" — skip if no Platform-Request cross-links here
4. Bulleted list — one link_to_page per cross-linked Platform-Request
5. H2 — "Users who demanded this (N)" where N is the Demand count
6. One Toggle block per demander, in chronological order by Date

## Inside each demander toggle

- **Toggle title** — verbatim Raw row title, then the user's Plan and Date in parentheses
- **Paragraph** — Email of the requester
- **Paragraph** — Plan
- **Paragraph** — Date
- **Paragraph(s)** — the original request body, verbatim (chunked into 2000-char rich_text segments if longer)
- **link_to_page** — to the Raw row in DB: Deduplicated Requests

## Why this shape

The page is a demand list, not a synthesis essay. PMs need to see who specifically asked for the capability so they can talk to those users. The verbatim title preserves the language the user used; the body inside the toggle lets the PM read full context without leaving Notion.
"""

SUB_FEATURE = """# Sub-feature template

A Sub-feature row groups related Granular Requests under a Feature. It is a container — Sub-features have no demanders of their own; they exist to organize the demand hierarchy.

**Database**: DB: Features
**Type value**: Sub-feature
**Parent item**: the Feature row this rolls up to

## Properties

- **Name** — Cluster name. Example: "Bulk scheduling", "Recurring posts", "Calendar view"
- **Summary** — One-sentence description of what this sub-cluster covers
- **Type** — Sub-feature
- **Parent item** — The Feature row
- **Status** — New at creation
- **Priority** — Unset until reviewed
- **Demanded by** — Leave empty (only Granular Request rows have demanders)
- **Demand count** — Leave empty

## Page body

Regenerated by the pipeline; never hand-edit.

In order:

1. H1 — Sub-feature name
2. Paragraph — the Summary
3. H2 — "Granular requests under this sub-feature"
4. Bulleted list — for each Granular Request whose Parent item is this Sub-feature, render: link_to_page to the Granular Request, " — ", Demand count, " demand(s)"

The list is sorted by Demand count descending so the most-demanded items appear first.
"""

FEATURE = """# Feature template

A Feature row is the top-level capability area in DB: Features. It is a pure container — Features hold Sub-features, which in turn hold Granular Requests. Features have no demanders directly.

**Database**: DB: Features
**Type value**: Feature
**Parent item**: empty (Features are the top of the hierarchy)

## Properties

- **Name** — Top-level area name. Example: "Publishing & Scheduling", "Analytics", "Integrations", "Account & Billing"
- **Summary** — 1-2 sentence area description
- **Type** — Feature
- **Parent item** — Empty
- **Status** — New at creation
- **Priority** — Unset
- **Demanded by** — Leave empty
- **Demand count** — Leave empty

## Page body

Regenerated by the pipeline; never hand-edit.

In order:

1. H1 — Feature name
2. Paragraph — the Summary
3. H2 — "Sub-features"
4. Bulleted list — for each Sub-feature whose Parent item is this Feature, render: link_to_page to the Sub-feature, " — ", count of Granular Requests under that Sub-feature, " granular request(s), ", total Demand count summed across those Granular Requests, " demand(s)"

The list is sorted by total demand descending.
"""

PLATFORM_REQUEST = """# Platform-Request template

A Platform-Request row is the aggregate page for one platform-scoped capability. It is the platform-side counterpart of a Granular Request: where a Granular Request rolls up demand for a feature regardless of platform, a Platform-Request rolls up demand for that feature on a specific platform.

**Database**: DB: Platforms
**Type value**: Platform-Request
**Parent item**: the Platform row

## Properties

- **Name** — Platform-scoped capability. Example: "TikTok bulk scheduling", "Instagram Stories scheduling", "LinkedIn carousel posts"
- **Summary** — One-sentence synthesis of the shared user need on this platform
- **Type** — Platform-Request
- **Parent item** — The Platform row
- **Granular Request** — Cross-link to the matching feature row in DB: Features. Leave empty only when there is genuinely no feature analogue (e.g. "Add Threads support" — a request for platform availability itself, with no underlying feature)
- **Status** — New at creation
- **Priority** — Unset
- **Demanded by** — Auto-populated. Every Raw row whose Platform-Requests relation includes this row
- **Demand count** — Auto rollup

## Page body

Regenerated by the pipeline; never hand-edit.

In order:

1. H1 — capability name
2. Paragraph — the Summary
3. H2 — "Underlying feature" — skip if Granular Request cross-link is empty
4. Paragraph — link_to_page to the linked Granular Request
5. H2 — "Users who demanded this on <platform> (N)" where <platform> is the parent Platform name and N is the Demand count
6. One Toggle block per demander, in chronological order by Date

## Inside each demander toggle

Same structure as the Granular Request template:

- **Toggle title** — verbatim Raw row title, then the user's Plan and Date in parentheses
- **Paragraph** — Email of the requester
- **Paragraph** — Plan
- **Paragraph** — Date
- **Paragraph(s)** — original request body, verbatim (chunked if longer than 2000 chars)
- **link_to_page** — to the Raw row in DB: Deduplicated Requests

## Why this shape

A Platform-Request matters when a feature has platform-specific demand patterns. The page makes the Platform vs Granular distinction obvious: at the top, what users want; just below, the underlying feature link; at the bottom, the demanders.
"""

PLATFORM = """# Platform template

A Platform row is the top-level platform in DB: Platforms. It is a pure container — Platforms hold Platform-Requests. Platforms have no demanders directly.

**Database**: DB: Platforms
**Type value**: Platform
**Parent item**: empty

## Properties

- **Name** — Platform name. Example: "TikTok", "Instagram", "LinkedIn", "X (Twitter)", "Facebook"
- **Type** — Platform
- **Parent item** — Empty
- **Summary** — Optional 1-line description
- **Status** — Unused
- **Priority** — Unused
- **Granular Request** — Unused on Platform rows
- **Demanded by** — Unused
- **Demand count** — Unused

## Page body

Regenerated by the pipeline; never hand-edit.

In order:

1. H1 — Platform name
2. Paragraph — short description (optional; can be omitted)
3. H2 — "Platform requests for <platform>"
4. Bulleted list — for each Platform-Request whose Parent item is this Platform, render: link_to_page to the Platform-Request, " — ", Demand count, " demand(s)"

The list is sorted by Demand count descending.
"""

TEMPLATES = [
    ("Granular Request template", GRANULAR_REQUEST),
    ("Sub-feature template",      SUB_FEATURE),
    ("Feature template",          FEATURE),
    ("Platform Request template", PLATFORM_REQUEST),
    ("Platform template",         PLATFORM),
]


# ---------------------------------------------------------------------------
# Operations
# ---------------------------------------------------------------------------
def upsert_template_page(parent, title, md):
    """Archive any existing sub-page with this title, then create a fresh one.

    Faster and more reliable than deleting child blocks one-by-one (which
    on a 32-block page is 32 throttled DELETE calls per template, and can
    hang on slow Notion responses)."""
    existing = find_child_page(parent, title)
    if existing:
        code, resp = call("PATCH", f"/pages/{existing}", {"archived": True})
        if code != 200:
            raise SystemExit(f"archive {title} failed: {resp}")
        verb = "[replace]"
    else:
        verb = "[new]    "

    body = {
        "parent": {"type": "page_id", "page_id": parent},
        "properties": {"title": [
            {"type": "text", "text": {"content": title}}]},
    }
    code, resp = call("POST", "/pages", body)
    if code != 200:
        raise SystemExit(f"create {title} failed: {resp}")
    page_id = resp["id"]

    blocks = md_to_blocks(md)
    append_blocks(page_id, blocks)
    print(f"  {verb} {title}  ({len(blocks)} blocks)", flush=True)
    return page_id


def log_run(touched):
    log_db = STATE["dbs"]["operations_log"]
    body = {
        "parent": {"database_id": log_db},
        "properties": {
            "Name": {"title": [{"type": "text", "text": {
                "content": "Templates written"}}]},
            "Date": {"date": {"start": datetime.now().date().isoformat()}},
            "Operation": {"select": {"name": "Schema build"}},
            "Source": {"rich_text": [{"type": "text", "text": {
                "content": "code/templates.py"}}]},
            "What changed": {"rich_text": [{"type": "text", "text": {"content": (
                "Wrote / refreshed 5 template sub-pages under Templates: "
                "Granular Request, Sub-feature, Feature, Platform Request, "
                "Platform. Each documents the row properties, page body "
                "structure, and intent.")}}]},
            "Affected count": {"number": touched},
        },
    }
    code, resp = call("POST", "/pages", body)
    if code != 200:
        print(f"WARN log failed: {resp}")


def main():
    print("Writing template definitions to Notion Templates page")
    print("=" * 60)
    parent = STATE["pages"]["templates"]
    page_ids = {}
    for title, md in TEMPLATES:
        page_ids[title] = upsert_template_page(parent, title, md)

    STATE.setdefault("pages", {}).update({
        "tpl_granular_request": page_ids["Granular Request template"],
        "tpl_sub_feature":      page_ids["Sub-feature template"],
        "tpl_feature":          page_ids["Feature template"],
        "tpl_platform_request": page_ids["Platform Request template"],
        "tpl_platform":         page_ids["Platform template"],
    })
    with open(HERE / "notion-state.json", "w") as f:
        json.dump(STATE, f, indent=2)

    log_run(touched=len(TEMPLATES))
    print("\nDone.")


if __name__ == "__main__":
    main()
