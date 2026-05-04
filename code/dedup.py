#!/usr/bin/env python3
"""Exact-match dedup pass over DB: All feature Request.

Key = SHA1( normalize(Name) || normalize(Body) || lower(Email) ).
Within a group sharing a key:
  - oldest by Date (tie-break: created_time) is canonical → Status=Unique,
    a corresponding row is created in DB: Deduplicated Requests
  - the rest → Status=Duplicate, with `Duplicate of` → canonical

Idempotent. Re-runs only act on `Processed=false` rows; a canonical
already processed in a prior run is reused without recreating its
Deduplicated Requests row.

Subcommands:
  run     — process all unprocessed rows
  status  — show the last 5 Dedup entries in DB: Operations Log
"""
import argparse
import hashlib
import json
import re
import sys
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
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def fail(msg):
    print(f"\nERROR: {msg}", file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------------------------------------
# Property accessors
# ---------------------------------------------------------------------------
def get_title(page):
    for p in page.get("properties", {}).values():
        if p.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in p.get("title", []))
    return ""


def get_rich_text(page, name):
    p = page.get("properties", {}).get(name, {})
    return "".join(t.get("plain_text", "") for t in p.get("rich_text", []))


def get_email(page, name):
    return page.get("properties", {}).get(name, {}).get("email") or ""


def get_date(page, name):
    p = page.get("properties", {}).get(name, {})
    return (p.get("date") or {}).get("start")


def is_processed(page):
    return page.get("properties", {}).get("Processed", {}).get("checkbox", False)


# ---------------------------------------------------------------------------
# Dedup key
# ---------------------------------------------------------------------------
URL_RE = re.compile(r"https?://\S+")
WS_RE = re.compile(r"\s+")


def normalize(s):
    if not s:
        return ""
    s = s.lower()
    s = URL_RE.sub("", s)
    s = WS_RE.sub(" ", s)
    return s.strip()


def dedup_key(row):
    name = normalize(get_title(row))
    body = normalize(get_rich_text(row, "Body"))
    email = (get_email(row, "Email") or "").lower().strip()
    return hashlib.sha1(f"{name}\x00{body}\x00{email}".encode()).hexdigest()


# ---------------------------------------------------------------------------
# Notion writes
# ---------------------------------------------------------------------------
def chunked_rich_text(text):
    """Notion caps each rich_text segment at 2000 chars."""
    if not text:
        return []
    return [{"type": "text", "text": {"content": text[i:i + 2000]}}
            for i in range(0, len(text), 2000)]


def fetch_all_afr_rows():
    afr_id = STATE["dbs"]["all_feature_request"]
    rows, cursor = [], None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        code, resp = call("POST", f"/databases/{afr_id}/query", body)
        if code != 200:
            fail(f"AFR query failed: {resp}")
        rows.extend(resp.get("results", []))
        if not resp.get("has_more"):
            break
        cursor = resp.get("next_cursor")
    return rows


def create_dedup_row(afr_row):
    raw_id = STATE["dbs"]["deduplicated_requests"]
    today = datetime.now().date().isoformat()

    name = get_title(afr_row)
    body = get_rich_text(afr_row, "Body")
    email = get_email(afr_row, "Email")
    plan = get_rich_text(afr_row, "Plan")
    date = get_date(afr_row, "Date")

    props = {
        "Name": {"title": chunked_rich_text(name) or [
            {"type": "text", "text": {"content": ""}}]},
        "Status": {"select": {"name": "Unique"}},
        "Source request": {"relation": [{"id": afr_row["id"]}]},
        "Processed date": {"date": {"start": today}},
    }
    if body:
        props["Body"] = {"rich_text": chunked_rich_text(body)}
    if email:
        props["Email"] = {"email": email}
    if plan:
        props["Plan"] = {"rich_text": chunked_rich_text(plan)}
    if date:
        props["Date"] = {"date": {"start": date}}

    code, resp = call("POST", "/pages",
                      {"parent": {"database_id": raw_id}, "properties": props})
    if code != 200:
        fail(f"create dedup row failed for {name!r}: {resp}")
    return resp["id"]


def patch_afr(afr_id, status, duplicate_of=None):
    today = datetime.now().date().isoformat()
    props = {
        "Status": {"select": {"name": status}},
        "Processed": {"checkbox": True},
        "Processed date": {"date": {"start": today}},
    }
    if duplicate_of:
        props["Duplicate of"] = {"relation": [{"id": duplicate_of}]}
    code, resp = call("PATCH", f"/pages/{afr_id}", {"properties": props})
    if code != 200:
        fail(f"patch AFR {afr_id} failed: {resp}")


def log_run(unique_count, duplicate_count):
    log_db = STATE["dbs"]["operations_log"]
    body = {
        "parent": {"database_id": log_db},
        "properties": {
            "Name": {"title": [{"type": "text", "text": {
                "content": "Dedup run"}}]},
            "Date": {"date": {"start": datetime.now().date().isoformat()}},
            "Operation": {"select": {"name": "Dedup"}},
            "Source": {"rich_text": [{"type": "text", "text": {
                "content": "code/dedup.py"}}]},
            "What changed": {"rich_text": [{"type": "text", "text": {"content": (
                f"Marked {unique_count} rows Unique and {duplicate_count} "
                f"Duplicate. Created {unique_count} corresponding rows in "
                f"DB: Deduplicated Requests.")}}]},
            "Affected count": {"number": unique_count + duplicate_count},
        },
    }
    code, resp = call("POST", "/pages", body)
    if code != 200:
        print(f"WARN: log write failed: {resp}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------
def cmd_run():
    print("Fetching All feature Request rows...")
    all_rows = fetch_all_afr_rows()
    unprocessed = [r for r in all_rows if not is_processed(r)]
    print(f"  {len(all_rows)} total, {len(unprocessed)} unprocessed")
    if not unprocessed:
        print("Nothing to do.")
        return

    # Group by key over ALL rows so partial prior runs are recoverable
    groups = {}
    for r in all_rows:
        groups.setdefault(dedup_key(r), []).append(r)

    def sort_key(r):
        return (get_date(r, "Date") or r["created_time"], r["created_time"])

    n_unique = n_dup = 0
    for group in groups.values():
        # Skip groups with no work to do
        if not any(not is_processed(r) for r in group):
            continue
        group.sort(key=sort_key)
        canonical = group[0]
        canon_title = (get_title(canonical) or "")[:60]

        if not is_processed(canonical):
            create_dedup_row(canonical)
            patch_afr(canonical["id"], "Unique")
            n_unique += 1
            print(f"  [unique] {canon_title!r}")

        for dup in group[1:]:
            if is_processed(dup):
                continue
            patch_afr(dup["id"], "Duplicate", duplicate_of=canonical["id"])
            n_dup += 1
            print(f"  [dup]    {(get_title(dup) or '')[:60]!r}  ->  {canon_title!r}")

    print(f"\n{n_unique} Unique, {n_dup} Duplicate, {n_unique + n_dup} total touched")
    log_run(n_unique, n_dup)


def cmd_status():
    log_db = STATE["dbs"]["operations_log"]
    body = {
        "filter": {"property": "Operation", "select": {"equals": "Dedup"}},
        "sorts": [{"property": "Date", "direction": "descending"}],
        "page_size": 5,
    }
    code, resp = call("POST", f"/databases/{log_db}/query", body)
    if code != 200:
        fail(f"status query failed: {resp}")
    results = resp.get("results", [])
    if not results:
        print("No Dedup runs in Operations Log.")
        return
    print(f"Last {len(results)} Dedup run(s):")
    for r in results:
        date = (r["properties"].get("Date", {}).get("date") or {}).get("start", "?")
        n = r["properties"].get("Affected count", {}).get("number")
        what = "".join(t.get("plain_text", "") for t in
                       r["properties"].get("What changed", {}).get("rich_text", []))
        print(f"  {date}  affected={n}  {what[:100]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["run", "status"])
    args = ap.parse_args()
    {"run": cmd_run, "status": cmd_status}[args.cmd]()


if __name__ == "__main__":
    main()
