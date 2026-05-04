#!/usr/bin/env python3
"""Classify Status=Unique Raw rows into Feature and Platform taxonomies.

Two subcommands:
  fetch   - snapshot unclassified Raw rows + current taxonomy + product
            context to code/classify-fetch.json for the classify skill.
  commit  - read code/classify-verdict.json (skill output), create new
            Feature / Sub-feature / Granular Request rows, new Platform /
            Platform-Request rows, set Raw row relations, render page
            bodies, append a row to DB: Operations Log.

Body update strategy: full render on creation; append-only (new demander
toggles + patch H2 count) on existing aggregate pages.

Re-running commit on the same verdict file is NOT idempotent — it will
duplicate rows for already-classified Raw rows. Re-fetch first.
"""
import argparse
import json
import re
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime, timezone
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


def fail(msg):
    print(f"\nERROR: {msg}", file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------------------------------------
# Property accessors
# ---------------------------------------------------------------------------
def title_of(page):
    for p in page.get("properties", {}).values():
        if p.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in p.get("title", []))
    return ""


def rich_text_of(page, name):
    p = page.get("properties", {}).get(name, {})
    return "".join(t.get("plain_text", "") for t in p.get("rich_text", []))


def email_of(page, name):
    return page.get("properties", {}).get(name, {}).get("email") or ""


def date_of(page, name):
    p = page.get("properties", {}).get(name, {})
    return (p.get("date") or {}).get("start")


def select_of(page, name):
    p = page.get("properties", {}).get(name, {})
    return ((p.get("select") or {}).get("name")) or ""


def relation_ids(page, name):
    p = page.get("properties", {}).get(name, {})
    return [r["id"] for r in p.get("relation", [])]


def rollup_number_of(page, name):
    p = page.get("properties", {}).get(name, {})
    rollup = p.get("rollup", {}) or {}
    return rollup.get("number") or 0


# ---------------------------------------------------------------------------
# Notion query / read
# ---------------------------------------------------------------------------
def query_db(db_id, body=None):
    rows, cursor = [], None
    while True:
        b = dict(body or {})
        b["page_size"] = 100
        if cursor:
            b["start_cursor"] = cursor
        code, resp = call("POST", f"/databases/{db_id}/query", b)
        if code != 200:
            fail(f"query {db_id} failed: {resp}")
        rows.extend(resp.get("results", []))
        if not resp.get("has_more"):
            break
        cursor = resp.get("next_cursor")
    return rows


def get_page_children(page_id):
    children, cursor = [], None
    while True:
        path = f"/blocks/{page_id}/children?page_size=100"
        if cursor:
            path += f"&start_cursor={cursor}"
        code, resp = call("GET", path)
        if code != 200:
            fail(f"children {page_id} failed: {resp}")
        children.extend(resp.get("results", []))
        if not resp.get("has_more"):
            break
        cursor = resp.get("next_cursor")
    return children


def page_plain_text(page_id):
    """Concatenate plain text from a page's top-level blocks."""
    out = []
    for c in get_page_children(page_id):
        t = c.get("type")
        block = c.get(t, {}) or {}
        rt = block.get("rich_text", []) or []
        text = "".join(r.get("plain_text", "") for r in rt)
        if text:
            out.append(text)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Block builders
# ---------------------------------------------------------------------------
def chunked_rich_text(text):
    if not text:
        return []
    return [{"type": "text", "text": {"content": text[i:i + 2000]}}
            for i in range(0, len(text), 2000)]


def heading_1(text):
    return {"object": "block", "type": "heading_1",
            "heading_1": {"rich_text": chunked_rich_text(text)}}


def heading_2(text):
    return {"object": "block", "type": "heading_2",
            "heading_2": {"rich_text": chunked_rich_text(text)}}


def paragraph(text):
    return {"object": "block", "type": "paragraph",
            "paragraph": {"rich_text": chunked_rich_text(text)}}


def page_mention_bullet(page_id):
    return {
        "object": "block", "type": "bulleted_list_item",
        "bulleted_list_item": {"rich_text": [
            {"type": "mention", "mention": {
                "type": "page", "page": {"id": page_id}}}
        ]},
    }


def link_to_page_block(page_id):
    return {"object": "block", "type": "link_to_page",
            "link_to_page": {"type": "page_id", "page_id": page_id}}


def demander_toggle(raw):
    """Build a toggle block for one Raw row demander."""
    title = raw.get("name") or "(untitled)"
    plan = raw.get("plan") or ""
    date = raw.get("date") or ""
    suffix_parts = [x for x in (plan, date) if x]
    suffix = f"  ({' · '.join(suffix_parts)})" if suffix_parts else ""

    children = []
    if raw.get("email"):
        children.append(paragraph(f"Email: {raw['email']}"))
    if raw.get("plan"):
        children.append(paragraph(f"Plan: {raw['plan']}"))
    if raw.get("date"):
        children.append(paragraph(f"Date: {raw['date']}"))
    body = raw.get("body") or ""
    if body:
        children.append(paragraph(body))
    children.append(link_to_page_block(raw["id"]))

    return {
        "object": "block", "type": "toggle",
        "toggle": {
            "rich_text": chunked_rich_text(f"{title}{suffix}"),
            "children": children,
        },
    }


# ---------------------------------------------------------------------------
# fetch
# ---------------------------------------------------------------------------
def fetch_socialpilot_context():
    page_id = STATE["pages"]["context"]
    return page_plain_text(page_id)


def fetch_unclassified_raws():
    db = STATE["dbs"]["deduplicated_requests"]
    body = {
        "filter": {
            "and": [
                {"property": "Status", "select": {"equals": "Unique"}},
                {"property": "Granular Request",
                 "relation": {"is_empty": True}},
            ],
        },
    }
    return query_db(db, body)


def fetch_feature_taxonomy():
    db = STATE["dbs"]["feature_request_database"]
    rows = query_db(db)

    features, sub_features, granulars = [], [], []
    for r in rows:
        t = select_of(r, "Type")
        if t == "Feature":
            features.append(r)
        elif t == "Sub-feature":
            sub_features.append(r)
        elif t == "Granular Request":
            granulars.append(r)

    sf_by_feat = {}
    for sf in sub_features:
        for pid in relation_ids(sf, "Parent item"):
            sf_by_feat.setdefault(pid, []).append(sf)

    gr_by_sf = {}
    for gr in granulars:
        for pid in relation_ids(gr, "Parent item"):
            gr_by_sf.setdefault(pid, []).append(gr)

    out = []
    for f in features:
        sf_list = []
        for sf in sf_by_feat.get(f["id"], []):
            gr_list = []
            for gr in gr_by_sf.get(sf["id"], []):
                gr_list.append({
                    "id": gr["id"],
                    "name": title_of(gr),
                    "summary": rich_text_of(gr, "Summary"),
                    "demand_count": rollup_number_of(gr, "Demand count"),
                })
            sf_list.append({
                "id": sf["id"],
                "name": title_of(sf),
                "summary": rich_text_of(sf, "Summary"),
                "type": "Sub-feature",
                "granular_requests": gr_list,
            })
        out.append({
            "id": f["id"],
            "name": title_of(f),
            "summary": rich_text_of(f, "Summary"),
            "type": "Feature",
            "sub_features": sf_list,
        })
    return out


def fetch_platform_taxonomy():
    db = STATE["dbs"]["platforms"]
    rows = query_db(db)

    platforms, prs = [], []
    for r in rows:
        t = select_of(r, "Type")
        if t == "Platform":
            platforms.append(r)
        elif t == "Platform-Request":
            prs.append(r)

    pr_by_plat = {}
    for pr in prs:
        for pid in relation_ids(pr, "Parent item"):
            pr_by_plat.setdefault(pid, []).append(pr)

    out = []
    for p in platforms:
        pr_list = []
        for pr in pr_by_plat.get(p["id"], []):
            gxr = relation_ids(pr, "Granular Request")
            pr_list.append({
                "id": pr["id"],
                "name": title_of(pr),
                "summary": rich_text_of(pr, "Summary"),
                "type": "Platform-Request",
                "granular_request_id": gxr[0] if gxr else None,
                "demand_count": rollup_number_of(pr, "Demand count"),
            })
        out.append({
            "id": p["id"],
            "name": title_of(p),
            "summary": rich_text_of(p, "Summary"),
            "type": "Platform",
            "platform_requests": pr_list,
        })
    return out


def cmd_fetch():
    print("Fetching unclassified Raw rows...", flush=True)
    raws = fetch_unclassified_raws()
    print(f"  {len(raws)} unclassified Raw rows", flush=True)

    raw_rows = [{
        "id": r["id"],
        "name": title_of(r),
        "body": rich_text_of(r, "Body"),
        "email": email_of(r, "Email"),
        "plan": rich_text_of(r, "Plan"),
        "date": date_of(r, "Date"),
    } for r in raws]

    print("Fetching Feature taxonomy...", flush=True)
    features = fetch_feature_taxonomy()
    n_sf = sum(len(f["sub_features"]) for f in features)
    n_gr = sum(len(sf["granular_requests"]) for f in features
               for sf in f["sub_features"])
    print(f"  {len(features)} features, {n_sf} sub-features, "
          f"{n_gr} granular requests", flush=True)

    print("Fetching Platform taxonomy...", flush=True)
    platforms = fetch_platform_taxonomy()
    n_pr = sum(len(p["platform_requests"]) for p in platforms)
    print(f"  {len(platforms)} platforms, {n_pr} platform-requests",
          flush=True)

    print("Fetching SocialPilot context page...", flush=True)
    context = fetch_socialpilot_context()
    print(f"  {len(context)} chars", flush=True)

    out = {
        "fetched_at": datetime.now(timezone.utc)
                      .replace(microsecond=0).isoformat()
                      .replace("+00:00", "Z"),
        "socialpilot_context": context,
        "raw_rows": raw_rows,
        "taxonomy": {
            "features": features,
            "platforms": platforms,
        },
    }
    out_path = HERE / "classify-fetch.json"
    with open(out_path, "w") as f:
        json.dump(out, f, indent=2)
    print(f"\nWrote {out_path}", flush=True)
    print("Now run the classify skill, then "
          "`python3 code/classify.py commit`.")


# ---------------------------------------------------------------------------
# commit — row creation
# ---------------------------------------------------------------------------
def create_row(db_id, props):
    code, resp = call("POST", "/pages",
                      {"parent": {"database_id": db_id},
                       "properties": props})
    if code != 200:
        fail(f"create row in {db_id} failed: {resp}")
    return resp["id"]


def append_blocks(page_id, blocks):
    if not blocks:
        return
    for i in range(0, len(blocks), 100):
        chunk = blocks[i:i + 100]
        code, resp = call("PATCH", f"/blocks/{page_id}/children",
                          {"children": chunk})
        if code != 200:
            fail(f"append_blocks failed for {page_id}: {resp}")


def update_block(block_id, body):
    code, resp = call("PATCH", f"/blocks/{block_id}", body)
    if code != 200:
        fail(f"update block {block_id} failed: {resp}")


def find_h2(page_id, prefix):
    """Find first heading_2 whose text starts with prefix.
    Returns (block_id, full_text) or (None, None)."""
    for c in get_page_children(page_id):
        if c.get("type") != "heading_2":
            continue
        rt = c.get("heading_2", {}).get("rich_text", [])
        text = "".join(r.get("plain_text", "") for r in rt)
        if text.startswith(prefix):
            return c["id"], text
    return None, None


COUNT_RE = re.compile(r"\((\d+)\)\s*$")


def patch_h2_count(page_id, base_prefix, additional):
    """Find H2 starting with `base_prefix`, parse its trailing (N), and
    rewrite to (N + additional). The full preserved text up to the count
    is the H2 base — we keep that intact and only update the number."""
    block_id, text = find_h2(page_id, base_prefix)
    if not block_id:
        return False
    m = COUNT_RE.search(text)
    prior = int(m.group(1)) if m else 0
    new_count = prior + additional
    base = text[:m.start()].rstrip() if m else text
    update_block(block_id, {
        "heading_2": {"rich_text": chunked_rich_text(
            f"{base} ({new_count})")}})
    return True


# Row creation ----------------------------------------------------------------
def create_feature(name, summary):
    db = STATE["dbs"]["feature_request_database"]
    props = {
        "Name": {"title": chunked_rich_text(name)},
        "Type": {"select": {"name": "Feature"}},
        "Status": {"select": {"name": "New"}},
    }
    if summary:
        props["Summary"] = {"rich_text": chunked_rich_text(summary)}
    page_id = create_row(db, props)
    blocks = [heading_1(name)]
    if summary:
        blocks.append(paragraph(summary))
    blocks.append(heading_2("Sub-features"))
    append_blocks(page_id, blocks)
    return page_id


def create_subfeature(name, summary, parent_feature_id):
    db = STATE["dbs"]["feature_request_database"]
    props = {
        "Name": {"title": chunked_rich_text(name)},
        "Type": {"select": {"name": "Sub-feature"}},
        "Parent item": {"relation": [{"id": parent_feature_id}]},
        "Status": {"select": {"name": "New"}},
    }
    if summary:
        props["Summary"] = {"rich_text": chunked_rich_text(summary)}
    page_id = create_row(db, props)
    blocks = [heading_1(name)]
    if summary:
        blocks.append(paragraph(summary))
    blocks.append(heading_2("Granular requests under this sub-feature"))
    append_blocks(page_id, blocks)
    return page_id


def create_granular(name, summary, parent_subfeature_id):
    db = STATE["dbs"]["feature_request_database"]
    props = {
        "Name": {"title": chunked_rich_text(name)},
        "Type": {"select": {"name": "Granular Request"}},
        "Parent item": {"relation": [{"id": parent_subfeature_id}]},
        "Status": {"select": {"name": "New"}},
    }
    if summary:
        props["Summary"] = {"rich_text": chunked_rich_text(summary)}
    return create_row(db, props)


def create_platform(name, summary):
    db = STATE["dbs"]["platforms"]
    props = {
        "Name": {"title": chunked_rich_text(name)},
        "Type": {"select": {"name": "Platform"}},
    }
    if summary:
        props["Summary"] = {"rich_text": chunked_rich_text(summary)}
    page_id = create_row(db, props)
    blocks = [heading_1(name)]
    if summary:
        blocks.append(paragraph(summary))
    blocks.append(heading_2(f"Platform requests for {name}"))
    append_blocks(page_id, blocks)
    return page_id


def create_platform_request(name, summary, parent_platform_id, granular_id):
    db = STATE["dbs"]["platforms"]
    props = {
        "Name": {"title": chunked_rich_text(name)},
        "Type": {"select": {"name": "Platform-Request"}},
        "Parent item": {"relation": [{"id": parent_platform_id}]},
        "Status": {"select": {"name": "New"}},
    }
    if granular_id:
        props["Granular Request"] = {"relation": [{"id": granular_id}]}
    if summary:
        props["Summary"] = {"rich_text": chunked_rich_text(summary)}
    return create_row(db, props)


def patch_raw_row(raw_id, granular_id, platform_request_ids):
    props = {
        "Status": {"select": {"name": "Classified"}},
        "Granular Request": {"relation": [{"id": granular_id}]},
        "Platform-Requests": {"relation": [
            {"id": pid} for pid in platform_request_ids]},
    }
    code, resp = call("PATCH", f"/pages/{raw_id}", {"properties": props})
    if code != 200:
        fail(f"patch raw {raw_id} failed: {resp}")


# ---------------------------------------------------------------------------
# Body renderers (full)
# ---------------------------------------------------------------------------
def render_granular_body(name, summary, platform_request_ids, demanders):
    blocks = [heading_1(name)]
    if summary:
        blocks.append(paragraph(summary))
    if platform_request_ids:
        blocks.append(heading_2("Underlying platform requests"))
        for pid in platform_request_ids:
            blocks.append(page_mention_bullet(pid))
    blocks.append(heading_2(
        f"Users who demanded this ({len(demanders)})"))
    for raw in demanders:
        blocks.append(demander_toggle(raw))
    return blocks


def render_pr_body(name, summary, granular_id, platform_name, demanders):
    blocks = [heading_1(name)]
    if summary:
        blocks.append(paragraph(summary))
    if granular_id:
        blocks.append(heading_2("Underlying feature"))
        blocks.append(page_mention_bullet(granular_id))
    blocks.append(heading_2(
        f"Users who demanded this on {platform_name} "
        f"({len(demanders)})"))
    for raw in demanders:
        blocks.append(demander_toggle(raw))
    return blocks


# ---------------------------------------------------------------------------
# Operations log
# ---------------------------------------------------------------------------
def log_classify_run(stats):
    log_db = STATE["dbs"]["operations_log"]
    msg = (
        f"Classified {stats['raws']} raw row(s). "
        f"Created {stats['new_features']} feature(s), "
        f"{stats['new_subfeatures']} sub-feature(s), "
        f"{stats['new_granulars']} granular request(s), "
        f"{stats['new_platforms']} platform(s), "
        f"{stats['new_prs']} platform-request(s). "
        f"Appended {stats['demanders_appended']} demander(s) to "
        f"existing aggregate page(s)."
    )
    body = {
        "parent": {"database_id": log_db},
        "properties": {
            "Name": {"title": [{"type": "text",
                                "text": {"content": "Classify run"}}]},
            "Date": {"date": {
                "start": datetime.now().date().isoformat()}},
            "Operation": {"select": {"name": "Classify"}},
            "Source": {"rich_text": [{"type": "text",
                                       "text": {"content": "code/classify.py"}}]},
            "What changed": {"rich_text": chunked_rich_text(msg)},
            "Affected count": {"number": stats["raws"]},
        },
    }
    code, resp = call("POST", "/pages", body)
    if code != 200:
        print(f"WARN log failed: {resp}", file=sys.stderr)


# ---------------------------------------------------------------------------
# commit — main
# ---------------------------------------------------------------------------
def cmd_commit():
    fetch_path = HERE / "classify-fetch.json"
    verdict_path = HERE / "classify-verdict.json"
    if not fetch_path.exists():
        fail(f"missing {fetch_path}")
    if not verdict_path.exists():
        fail(f"missing {verdict_path}")

    fetch_data = json.load(open(fetch_path))
    verdict_data = json.load(open(verdict_path))
    raw_lookup = {r["id"]: r for r in fetch_data["raw_rows"]}

    # Pre-populate caches from existing taxonomy
    feature_by_name = {}
    subfeature_by_key = {}        # (feature_id, name_lc) -> id
    granular_by_key = {}          # (subfeature_id, name_lc) -> id
    granular_name = {}            # gr_id -> name
    granular_summary = {}         # gr_id -> summary

    for f in fetch_data["taxonomy"]["features"]:
        feature_by_name[f["name"].strip().lower()] = f["id"]
        for sf in f["sub_features"]:
            subfeature_by_key[(f["id"], sf["name"].strip().lower())] = sf["id"]
            for gr in sf["granular_requests"]:
                k = (sf["id"], gr["name"].strip().lower())
                granular_by_key[k] = gr["id"]
                granular_name[gr["id"]] = gr["name"]
                granular_summary[gr["id"]] = gr.get("summary") or ""

    platform_by_name = {}
    pr_by_key = {}                # (platform_id, name_lc) -> id
    pr_name = {}                  # pr_id -> name
    pr_summary = {}               # pr_id -> summary
    pr_parent = {}                # pr_id -> platform_id
    pr_granular = {}              # pr_id -> granular_id (cross-link)
    platform_name_by_id = {}

    for p in fetch_data["taxonomy"]["platforms"]:
        platform_by_name[p["name"].strip().lower()] = p["id"]
        platform_name_by_id[p["id"]] = p["name"]
        for pr in p["platform_requests"]:
            pr_by_key[(p["id"], pr["name"].strip().lower())] = pr["id"]
            pr_name[pr["id"]] = pr["name"]
            pr_summary[pr["id"]] = pr.get("summary") or ""
            pr_parent[pr["id"]] = p["id"]
            if pr.get("granular_request_id"):
                pr_granular[pr["id"]] = pr["granular_request_id"]

    new_granulars = set()
    new_prs = set()
    granular_demanders = {}        # gr_id -> [raw dict]
    pr_demanders = {}              # pr_id -> [raw dict]
    granular_pr_xrefs = {}         # gr_id -> set(pr_id)

    stats = {
        "raws": 0, "new_features": 0, "new_subfeatures": 0,
        "new_granulars": 0, "new_platforms": 0, "new_prs": 0,
        "demanders_appended": 0,
    }

    # ---- pass 1: resolve and create rows, patch raw rows ----
    for verdict in verdict_data["verdicts"]:
        raw_id = verdict["raw_id"]
        raw = raw_lookup.get(raw_id)
        if not raw:
            print(f"  WARN: verdict references unknown raw_id {raw_id}",
                  file=sys.stderr)
            continue
        stats["raws"] += 1

        # ---- granular request ----
        gr_node = verdict["granular_request"]
        if gr_node["match"] == "existing":
            gr_id = gr_node["id"]
        else:
            sf_node = gr_node["sub_feature"]
            if sf_node["match"] == "existing":
                sf_id = sf_node["id"]
            else:
                f_node = sf_node["feature"]
                if f_node["match"] == "existing":
                    f_id = f_node["id"]
                else:
                    f_name = f_node["name"]
                    f_summary = f_node.get("summary") or ""
                    fkey = f_name.strip().lower()
                    if fkey in feature_by_name:
                        f_id = feature_by_name[fkey]
                    else:
                        f_id = create_feature(f_name, f_summary)
                        feature_by_name[fkey] = f_id
                        stats["new_features"] += 1
                        print(f"  + feature   {f_name!r}", flush=True)
                sf_name = sf_node["name"]
                sf_summary = sf_node.get("summary") or ""
                skey = (f_id, sf_name.strip().lower())
                if skey in subfeature_by_key:
                    sf_id = subfeature_by_key[skey]
                else:
                    sf_id = create_subfeature(sf_name, sf_summary, f_id)
                    subfeature_by_key[skey] = sf_id
                    stats["new_subfeatures"] += 1
                    print(f"  + sub-feat  {sf_name!r}", flush=True)

            gr_name_v = gr_node["name"]
            gr_sum_v = gr_node.get("summary") or ""
            gkey = (sf_id, gr_name_v.strip().lower())
            if gkey in granular_by_key:
                gr_id = granular_by_key[gkey]
            else:
                gr_id = create_granular(gr_name_v, gr_sum_v, sf_id)
                granular_by_key[gkey] = gr_id
                granular_name[gr_id] = gr_name_v
                granular_summary[gr_id] = gr_sum_v
                new_granulars.add(gr_id)
                stats["new_granulars"] += 1
                print(f"  + granular  {gr_name_v!r}", flush=True)

        granular_demanders.setdefault(gr_id, []).append(raw)

        # ---- platform requests ----
        pr_ids = []
        for pr_node in verdict.get("platform_requests", []) or []:
            if pr_node["match"] == "existing":
                pr_id = pr_node["id"]
            else:
                plat_node = pr_node["platform"]
                if plat_node["match"] == "existing":
                    plat_id = plat_node["id"]
                else:
                    plat_name_v = plat_node["name"]
                    plat_sum_v = plat_node.get("summary") or ""
                    pkey = plat_name_v.strip().lower()
                    if pkey in platform_by_name:
                        plat_id = platform_by_name[pkey]
                    else:
                        plat_id = create_platform(plat_name_v, plat_sum_v)
                        platform_by_name[pkey] = plat_id
                        platform_name_by_id[plat_id] = plat_name_v
                        stats["new_platforms"] += 1
                        print(f"  + platform  {plat_name_v!r}", flush=True)
                pr_name_v = pr_node["name"]
                pr_sum_v = pr_node.get("summary") or ""
                rkey = (plat_id, pr_name_v.strip().lower())
                if rkey in pr_by_key:
                    pr_id = pr_by_key[rkey]
                else:
                    pr_id = create_platform_request(
                        pr_name_v, pr_sum_v, plat_id, gr_id)
                    pr_by_key[rkey] = pr_id
                    pr_name[pr_id] = pr_name_v
                    pr_summary[pr_id] = pr_sum_v
                    pr_parent[pr_id] = plat_id
                    pr_granular[pr_id] = gr_id
                    new_prs.add(pr_id)
                    stats["new_prs"] += 1
                    plat_name = platform_name_by_id[plat_id]
                    print(f"  + plat-req  {pr_name_v!r} ({plat_name})",
                          flush=True)

            granular_pr_xrefs.setdefault(gr_id, set()).add(pr_id)
            pr_demanders.setdefault(pr_id, []).append(raw)
            pr_ids.append(pr_id)

        # ---- patch raw row ----
        patch_raw_row(raw_id, gr_id, pr_ids)
        title_short = (raw.get("name") or "")[:60]
        print(f"  ⇒ classified  {title_short!r}", flush=True)

    # ---- pass 2: render bodies ----
    print("\nRendering page bodies...", flush=True)
    for gr_id, demanders in granular_demanders.items():
        if gr_id in new_granulars:
            xrefs = sorted(granular_pr_xrefs.get(gr_id, set()))
            blocks = render_granular_body(
                granular_name[gr_id],
                granular_summary.get(gr_id, ""),
                xrefs, demanders)
            append_blocks(gr_id, blocks)
        else:
            patch_h2_count(gr_id, "Users who demanded this", len(demanders))
            append_blocks(gr_id, [demander_toggle(d) for d in demanders])
            stats["demanders_appended"] += len(demanders)

    for pr_id, demanders in pr_demanders.items():
        if pr_id in new_prs:
            plat_id = pr_parent[pr_id]
            plat_name = platform_name_by_id.get(plat_id, "")
            blocks = render_pr_body(
                pr_name[pr_id], pr_summary.get(pr_id, ""),
                pr_granular.get(pr_id), plat_name, demanders)
            append_blocks(pr_id, blocks)
        else:
            patch_h2_count(pr_id, "Users who demanded this on ",
                           len(demanders))
            append_blocks(pr_id, [demander_toggle(d) for d in demanders])
            stats["demanders_appended"] += len(demanders)

    log_classify_run(stats)

    print(
        f"\nDone."
        f"\n  raw rows classified:   {stats['raws']}"
        f"\n  new features:          {stats['new_features']}"
        f"\n  new sub-features:      {stats['new_subfeatures']}"
        f"\n  new granular reqs:     {stats['new_granulars']}"
        f"\n  new platforms:         {stats['new_platforms']}"
        f"\n  new platform reqs:     {stats['new_prs']}"
        f"\n  demanders appended:    {stats['demanders_appended']}"
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["fetch", "commit"])
    args = ap.parse_args()
    {"fetch": cmd_fetch, "commit": cmd_commit}[args.cmd]()


if __name__ == "__main__":
    main()
