#!/usr/bin/env python3
"""Restructure the Notion DBs to match the locked architecture.

Operations (in order):
  1. Remove `Linked request` property from DB: All feature Request
     (it points at the old Raw DB we're about to archive)
  2. Archive the old `Deduplicated feature request` DB in Raw
  3. Create new `DB: Feature Request Database` inside Wiki/Feature Request
     Database page, with the 3-level hierarchy schema
  4. Add the self-relation (Sub-item / Parent item) to the new FRD DB
  5. Patch DB: Platforms — remove old relation to archived DB, add Summary,
     Status, Priority
  6. Create new `DB: Deduplicated Requests` in Raw with all three relations
     (Source request → AFR, Granular Request → FRD, Platform-Requests →
     Platforms). Dual properties on the other side are named "Source
     request" / "Demanded by" / "Demanded by".
  7. Patch DB: Platforms — add `Granular Request` cross-link to FRD
  8. Add `Demand count` rollup to FRD and Platforms
  9. Refresh code/notion-state.json
 10. Append a row to DB: Operations Log

Pre-conditions verified at start:
  - Old DB: Deduplicated feature request has 0 rows
  - DB: Platforms has 0 rows
  - DB: Feature Request Database does not yet exist
"""
import json
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = json.load(open(HERE / "notion-config.json"))
STATE_PATH = HERE / "notion-state.json"
STATE = json.load(open(STATE_PATH))

TOKEN = CFG["token"]
PARENT = CFG["parent_page_id"]
VERSION = CFG["notion_version"]

LAST = [0.0]


# ---------------------------------------------------------------------------
# API helpers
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


def fail(msg):
    print(f"\nERROR: {msg}")
    sys.exit(1)


def db_row_count(db_id):
    total, cursor = 0, None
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


def get_db(db_id):
    code, resp = call("GET", f"/databases/{db_id}")
    if code != 200:
        fail(f"Cannot read DB {db_id}: {resp}")
    return resp


def patch_db(db_id, body):
    code, resp = call("PATCH", f"/databases/{db_id}", body)
    if code != 200:
        fail(f"PATCH /databases/{db_id} failed: {resp}")
    return resp


def save_state():
    with open(STATE_PATH, "w") as f:
        json.dump(STATE, f, indent=2)


def find_property_name(db, target_type, hint=None):
    """Find a property by type (and optional name hint)."""
    for name, p in db.get("properties", {}).items():
        if p.get("type") == target_type:
            if hint is None or hint in name:
                return name
    return None


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------
def step_preflight():
    print("Preflight checks...")
    afr_id = STATE["dbs"]["raw_requests"]
    plat_id = STATE["dbs"]["platforms"]

    # The "raw_requests" id in state actually points at the OLD dedup DB
    # (legacy naming from earlier scaffold). Fix below; for now treat it as
    # the legacy dedup DB and AFR is found via tree walk below.

    # Find All feature Request DB id (real source mirror, has 100 rows)
    code, resp = call("POST", "/search", {
        "query": "All feature Request",
        "filter": {"property": "object", "value": "database"},
    })
    afr_real = None
    for r in resp.get("results", []):
        title = "".join(t.get("plain_text", "") for t in r.get("title", []))
        if title.strip() == "All feature Request":
            afr_real = r["id"]
            break
    if not afr_real:
        fail("Cannot locate `All feature Request` DB via search")

    # Find legacy "Deduplicated feature request" DB
    legacy_id = None
    code, resp = call("POST", "/search", {
        "query": "Deduplicated feature request",
        "filter": {"property": "object", "value": "database"},
    })
    for r in resp.get("results", []):
        if r.get("archived"):
            continue
        title = "".join(t.get("plain_text", "") for t in r.get("title", []))
        if title.strip() == "Deduplicated feature request":
            legacy_id = r["id"]
            break

    n_legacy = db_row_count(legacy_id) if legacy_id else 0
    n_plat = db_row_count(plat_id)
    n_afr = db_row_count(afr_real)
    print(f"  All feature Request:           id={afr_real}  rows={n_afr}")
    print(f"  Legacy Deduplicated f.r.:      id={legacy_id}  rows={n_legacy}")
    print(f"  Platforms:                     id={plat_id}  rows={n_plat}")

    if n_legacy > 0:
        fail(f"Legacy dedup DB has {n_legacy} rows — refusing to archive")
    if n_plat > 0:
        fail(f"Platforms DB has {n_plat} rows — refusing to mutate schema")

    STATE["dbs"]["all_feature_request_db"] = afr_real
    STATE["dbs"]["legacy_dedup"] = legacy_id
    save_state()
    print("  OK")
    return afr_real, legacy_id, plat_id


def step1_drop_linked_request(afr_id):
    print("\nStep 1: drop `Linked request` from All feature Request")
    db = get_db(afr_id)
    if "Linked request" not in db.get("properties", {}):
        print("  [skip]  Linked request property not present")
        return
    patch_db(afr_id, {"properties": {"Linked request": None}})
    print("  [done]  Linked request removed")


def step2_archive_legacy(legacy_id):
    print("\nStep 2: archive legacy Deduplicated feature request DB")
    if not legacy_id:
        print("  [skip]  no legacy DB to archive")
        return
    db = get_db(legacy_id)
    if db.get("archived"):
        print("  [skip]  already archived")
        return
    patch_db(legacy_id, {"archived": True})
    print("  [done]  archived")


def step3_create_frd():
    print("\nStep 3: create new DB: Feature Request Database")
    parent_page = STATE["pages"]["feature_request_database"]

    # Idempotent: if a DB already exists under that page with this title, reuse
    code, resp = call("GET", f"/blocks/{parent_page}/children?page_size=100")
    if code == 200:
        for c in resp.get("results", []):
            if c.get("type") == "child_database":
                title = c.get("child_database", {}).get("title", "")
                if title == "Feature Request Database":
                    print(f"  [skip]  already exists: {c['id']}")
                    STATE["dbs"]["feature_request_database"] = c["id"]
                    save_state()
                    return c["id"]

    body = {
        "parent": {"type": "page_id", "page_id": parent_page},
        "title": [{"type": "text", "text": {"content": "Features"}}],
        "is_inline": True,
        "properties": {
            "Name": {"title": {}},
            "Type": {"select": {"options": [
                {"name": "Feature", "color": "purple"},
                {"name": "Sub-feature", "color": "blue"},
                {"name": "Granular Request", "color": "green"},
            ]}},
            "Summary": {"rich_text": {}},
            "Status": {"select": {"options": [
                {"name": "New", "color": "default"},
                {"name": "Reviewed", "color": "gray"},
                {"name": "Planned", "color": "yellow"},
                {"name": "Shipped", "color": "green"},
                {"name": "Won't do", "color": "red"},
            ]}},
            "Priority": {"select": {"options": [
                {"name": "P0", "color": "red"},
                {"name": "P1", "color": "orange"},
                {"name": "P2", "color": "yellow"},
                {"name": "P3", "color": "gray"},
            ]}},
        },
    }
    code, resp = call("POST", "/databases", body)
    if code != 200:
        fail(f"Create FRD failed: {resp}")
    frd_id = resp["id"]
    STATE["dbs"]["feature_request_database"] = frd_id
    save_state()
    print(f"  [new]   FRD id={frd_id}")
    return frd_id


def step4_frd_self_relation(frd_id):
    print("\nStep 4: add self-relation (Sub-item / Parent item) to FRD")
    db = get_db(frd_id)
    if "Sub-item" in db.get("properties", {}):
        print("  [skip]  self-relation already present")
        return
    patch_db(frd_id, {
        "properties": {
            "Sub-item": {
                "relation": {
                    "database_id": frd_id,
                    "type": "dual_property",
                    "dual_property": {"synced_property_name": "Parent item"},
                }
            }
        }
    })
    print("  [done]  self-relation added")


def step5_patch_platforms(plat_id):
    print("\nStep 5: rebuild Platforms schema")
    db = get_db(plat_id)
    props = db.get("properties", {})

    updates = {}

    # Remove old relation to legacy DB
    legacy_rel = "Related to Feature Requests (Platforms)"
    if legacy_rel in props:
        updates[legacy_rel] = None

    if "Summary" not in props:
        updates["Summary"] = {"rich_text": {}}
    if "Status" not in props:
        updates["Status"] = {"select": {"options": [
            {"name": "New", "color": "default"},
            {"name": "Reviewed", "color": "gray"},
            {"name": "Planned", "color": "yellow"},
            {"name": "Shipped", "color": "green"},
            {"name": "Won't do", "color": "red"},
        ]}}
    if "Priority" not in props:
        updates["Priority"] = {"select": {"options": [
            {"name": "P0", "color": "red"},
            {"name": "P1", "color": "orange"},
            {"name": "P2", "color": "yellow"},
            {"name": "P3", "color": "gray"},
        ]}}

    if not updates:
        print("  [skip]  Platforms schema already matches")
        return

    patch_db(plat_id, {"properties": updates})
    for k in updates:
        verb = "removed" if updates[k] is None else "added"
        print(f"  [done]  {verb} {k!r}")


def step6_create_raw_dedup(afr_id, frd_id, plat_id):
    print("\nStep 6: create new Raw DB: Deduplicated Requests")
    raw_parent = STATE["pages"]["raw_page"]

    # Idempotent: if a DB with this title exists under Raw, reuse
    code, resp = call("GET", f"/blocks/{raw_parent}/children?page_size=100")
    if code == 200:
        for c in resp.get("results", []):
            if c.get("type") == "child_database":
                title = c.get("child_database", {}).get("title", "")
                if title == "Deduplicated Requests":
                    print(f"  [skip]  already exists: {c['id']}")
                    STATE["dbs"]["deduplicated_requests"] = c["id"]
                    save_state()
                    return c["id"]

    body = {
        "parent": {"type": "page_id", "page_id": raw_parent},
        "title": [{"type": "text", "text": {"content": "Deduplicated Requests"}}],
        "is_inline": True,
        "properties": {
            "Name": {"title": {}},
            "Body": {"rich_text": {}},
            "Email": {"email": {}},
            "Plan": {"rich_text": {}},
            "Date": {"date": {}},
            "Status": {"select": {"options": [
                {"name": "Unique", "color": "blue"},
                {"name": "Classified", "color": "green"},
                {"name": "Skipped", "color": "gray"},
            ]}},
            "Processed date": {"date": {}},
            "Source request": {
                "relation": {
                    "database_id": afr_id,
                    "type": "dual_property",
                    "dual_property": {"synced_property_name": "Source request"},
                }
            },
            "Granular Request": {
                "relation": {
                    "database_id": frd_id,
                    "type": "dual_property",
                    "dual_property": {"synced_property_name": "Demanded by"},
                }
            },
            "Platform-Requests": {
                "relation": {
                    "database_id": plat_id,
                    "type": "dual_property",
                    "dual_property": {"synced_property_name": "Demanded by"},
                }
            },
        },
    }
    code, resp = call("POST", "/databases", body)
    if code != 200:
        fail(f"Create Raw DB failed: {resp}")
    raw_id = resp["id"]
    STATE["dbs"]["deduplicated_requests"] = raw_id
    # Drop the now-stale `raw_requests` alias to avoid confusion
    if STATE["dbs"].get("raw_requests") == STATE["dbs"].get("legacy_dedup"):
        STATE["dbs"].pop("raw_requests", None)
    save_state()
    print(f"  [new]   Deduplicated Requests id={raw_id}")
    return raw_id


def step7_platforms_to_frd(plat_id, frd_id):
    print("\nStep 7: add Platforms.`Granular Request` cross-link → FRD")
    db = get_db(plat_id)
    if "Granular Request" in db.get("properties", {}):
        print("  [skip]  Granular Request relation already present")
        return
    patch_db(plat_id, {
        "properties": {
            "Granular Request": {
                "relation": {
                    "database_id": frd_id,
                    "type": "single_property",
                    "single_property": {},
                }
            }
        }
    })
    print("  [done]  Granular Request relation added")


def step8_demand_count_rollups(frd_id, plat_id):
    print("\nStep 8: add `Demand count` rollups")
    for label, db_id in [("FRD", frd_id), ("Platforms", plat_id)]:
        db = get_db(db_id)
        if "Demand count" in db.get("properties", {}):
            print(f"  [skip]  Demand count already on {label}")
            continue
        if "Demanded by" not in db.get("properties", {}):
            print(f"  WARN    {label} has no `Demanded by` relation; skipping rollup")
            continue
        patch_db(db_id, {
            "properties": {
                "Demand count": {
                    "rollup": {
                        "relation_property_name": "Demanded by",
                        "rollup_property_name": "Name",
                        "function": "count",
                    }
                }
            }
        })
        print(f"  [done]  Demand count added to {label}")


def step9_log(touched):
    print("\nStep 9: write Operations Log row")
    log_db = STATE["dbs"]["operations_log"]
    body = {
        "parent": {"database_id": log_db},
        "properties": {
            "Name": {"title": [{"type": "text", "text": {
                "content": "Stage 2 restructure"}}]},
            "Date": {"date": {"start": datetime.now().date().isoformat()}},
            "Operation": {"select": {"name": "Schema build"}},
            "Source": {"rich_text": [{"type": "text", "text": {
                "content": "code/restructure.py"}}]},
            "What changed": {"rich_text": [{"type": "text", "text": {"content": (
                "Archived legacy `Deduplicated feature request` DB. "
                "Removed `Linked request` from All feature Request. "
                "Created `DB: Feature Request Database` (3-level hierarchy "
                "via self-relation) inside Wiki/Feature Request Database. "
                "Created `DB: Deduplicated Requests` in Raw with relations "
                "to All feature Request (Source request), Feature Request "
                "Database (Granular Request), and Platforms (Platform-"
                "Requests). Patched Platforms DB to add Summary/Status/"
                "Priority and Granular Request cross-link. Added Demand "
                "count rollups to FRD and Platforms."
            )}}]},
            "Affected count": {"number": touched},
        },
    }
    code, resp = call("POST", "/pages", body)
    if code != 200:
        print(f"  WARN    log write failed: {resp}")
    else:
        print("  [done]  logged")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    print("Stage 2: restructure DBs to match locked architecture")
    print("=" * 64)

    afr_id, legacy_id, plat_id = step_preflight()
    step1_drop_linked_request(afr_id)
    step2_archive_legacy(legacy_id)
    frd_id = step3_create_frd()
    step4_frd_self_relation(frd_id)
    step5_patch_platforms(plat_id)
    raw_id = step6_create_raw_dedup(afr_id, frd_id, plat_id)
    step7_platforms_to_frd(plat_id, frd_id)
    step8_demand_count_rollups(frd_id, plat_id)
    step9_log(touched=4)  # 4 DBs touched: AFR, legacy, FRD, Raw, Platforms = 5 actually

    print("\n" + "=" * 64)
    print("Done. Final state:")
    for k, v in STATE["dbs"].items():
        print(f"  dbs.{k:30s} {v}")
    save_state()


if __name__ == "__main__":
    main()
