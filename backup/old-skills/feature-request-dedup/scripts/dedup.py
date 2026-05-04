#!/usr/bin/env python3
import argparse
import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

STATE_FILE = "raw/deduplicated/.dedup-state.json"
SOURCE_DIR = "all_feature_request"
OUTPUT_DIR = "raw/deduplicated"


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def extract_fields(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    title = None
    for line in lines:
        m = re.match(r"^#\s+(.+)", line)
        if m:
            title = m.group(1).strip()
            break

    description = ""
    for line in lines:
        m = re.match(r"^Describe the problem[^:]*:\s*(.*)", line, re.IGNORECASE)
        if m:
            description = m.group(1).strip()
            break

    return title, description


def make_hash(title: str, description: str) -> str:
    key = normalize(title) + "||" + normalize(description)
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def load_state(state_path: Path) -> dict:
    if state_path.exists():
        return json.loads(state_path.read_text())
    return {"last_run": None, "seen_hashes": {}}


def save_state(state_path: Path, state: dict):
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".", help="Project root directory")
    parser.add_argument("--force-full-scan", action="store_true")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    source = root / SOURCE_DIR
    output = root / OUTPUT_DIR
    state_path = root / STATE_FILE

    output.mkdir(parents=True, exist_ok=True)
    state = load_state(state_path)

    last_run_ts = None
    if not args.force_full_scan and state.get("last_run"):
        last_run_ts = datetime.fromisoformat(state["last_run"]).timestamp()

    all_files = sorted(source.glob("*.md"))
    if last_run_ts:
        candidates = [f for f in all_files if f.stat().st_mtime > last_run_ts]
    else:
        candidates = all_files

    scanned = 0
    copied = 0
    skipped_dup = 0
    skipped_warn = 0

    for f in candidates:
        scanned += 1
        title, description = extract_fields(f)

        if not title:
            print(f"  WARN  missing title: {f.name}")
            skipped_warn += 1
            continue

        h = make_hash(title, description)

        if h in state["seen_hashes"]:
            skipped_dup += 1
            continue

        dest = output / f.name
        if dest.exists():
            print(f"  WARN  name collision, skipping: {f.name}")
            skipped_warn += 1
            continue

        shutil.copy2(f, dest)
        state["seen_hashes"][h] = f.name
        copied += 1

    state["last_run"] = datetime.now(timezone.utc).isoformat()
    save_state(state_path, state)

    print(f"\nDedup complete")
    print(f"  Scanned  : {scanned}")
    print(f"  Copied   : {copied} unique files → {OUTPUT_DIR}/")
    print(f"  Skipped  : {skipped_dup} duplicates")
    if skipped_warn:
        print(f"  Warnings : {skipped_warn} files missing title/description")
    print(f"  Source ({SOURCE_DIR}/) was not modified.")


if __name__ == "__main__":
    main()
