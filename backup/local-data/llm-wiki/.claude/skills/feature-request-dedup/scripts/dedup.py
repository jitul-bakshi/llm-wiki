#!/usr/bin/env python3
"""
Feature Request Deduplication Script — llm-wiki
------------------------------------------------
Scans all_feature_request/ for new .md files since last run,
deduplicates by (H1 title + problem description),
copies unique files to raw/deduplicated/ (the project's source of truth).

State file lives at: raw/deduplicated/.dedup-state.json

Usage:
    python dedup.py --root /path/to/llm-wiki
    python dedup.py --root /path/to/llm-wiki --force-full-scan
    python dedup.py --root .   (from inside llm-wiki/)
"""

import argparse
import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path


SOURCE_DIR = "all_feature_request"
OUTPUT_DIR = "raw/deduplicated"
STATE_FILE = ".dedup-state.json"


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def extract_fields(content: str) -> tuple:
    """
    Extract H1 title and problem description from .md content.
    Returns (title, description) or (None, None) if not parseable.
    """
    title = None
    description = None

    for line in content.splitlines():
        stripped = line.strip()

        if title is None and stripped.startswith("# "):
            title = stripped[2:].strip()

        if description is None and "Describe the problem" in stripped and ":" in stripped:
            desc = stripped.split(":", 1)[1].strip()
            if desc:
                description = desc

    return title, description


def compute_hash(title: str, description: str) -> str:
    key = normalize(title) + "||" + normalize(description)
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def load_state(output_dir: Path) -> dict:
    state_path = output_dir / STATE_FILE
    if state_path.exists():
        with open(state_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"last_run": None, "seen_hashes": {}}


def save_state(output_dir: Path, state: dict):
    state_path = output_dir / STATE_FILE
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def run_dedup(root: Path, force_full_scan: bool = False):
    source_dir = root / SOURCE_DIR
    output_dir = root / OUTPUT_DIR

    # Validate source exists
    if not source_dir.exists():
        print(f"ERROR: Source folder not found: {source_dir}")
        print(f"Expected '{SOURCE_DIR}/' inside: {root}")
        return

    # Create raw/deduplicated/ if it doesn't exist yet
    output_dir.mkdir(parents=True, exist_ok=True)

    # Load state
    state = load_state(output_dir)
    now_str = datetime.now(timezone.utc).isoformat()

    last_run = None
    if not force_full_scan and state.get("last_run"):
        last_run = datetime.fromisoformat(state["last_run"])

    seen_hashes: dict = state.get("seen_hashes", {})

    # Collect candidate files
    all_md_files = sorted(source_dir.glob("*.md"))

    if last_run:
        candidate_files = [
            f for f in all_md_files
            if datetime.fromtimestamp(f.stat().st_mtime, tz=timezone.utc) > last_run
        ]
        print(f"Last run : {last_run.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        print(f"New files: {len(candidate_files)} (out of {len(all_md_files)} total in {SOURCE_DIR}/)")
    else:
        candidate_files = all_md_files
        reason = "force-full-scan" if force_full_scan else "no previous run"
        print(f"Scanning all {len(all_md_files)} file(s) in {SOURCE_DIR}/ ({reason})")

    if not candidate_files:
        print("\nNo new files since last run. Nothing to do.")
        state["last_run"] = now_str
        save_state(output_dir, state)
        return

    # Process files
    unique_count = 0
    duplicate_count = 0
    skipped_count = 0
    duplicate_log = []
    warning_log = []

    for md_file in candidate_files:
        try:
            content = md_file.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            warning_log.append(f"  WARN  Could not read {md_file.name}: {e}")
            skipped_count += 1
            continue

        title, description = extract_fields(content)

        if not title or not description:
            warning_log.append(f"  WARN  Skipped (missing title or description): {md_file.name}")
            skipped_count += 1
            continue

        file_hash = compute_hash(title, description)

        if file_hash in seen_hashes:
            original = seen_hashes[file_hash]["kept_file"]
            duplicate_log.append(
                f"  DUP   {md_file.name}\n"
                f"        └─ duplicate of: {original}"
            )
            duplicate_count += 1
        else:
            dest = output_dir / md_file.name
            if dest.exists():
                warning_log.append(
                    f"  WARN  {md_file.name} already exists in {OUTPUT_DIR}/ — skipped copy (hash recorded)"
                )
            else:
                shutil.copy2(md_file, dest)

            seen_hashes[file_hash] = {
                "kept_file": md_file.name,
                "first_seen": now_str,
            }
            unique_count += 1

    # Save state
    state["last_run"] = now_str
    state["seen_hashes"] = seen_hashes
    save_state(output_dir, state)

    # Report
    print()
    print("=" * 56)
    print("  DEDUPLICATION COMPLETE")
    print("=" * 56)
    print(f"  Scanned   : {len(candidate_files)} file(s)")
    print(f"  Unique    : {unique_count}  → copied to {OUTPUT_DIR}/")
    print(f"  Duplicates: {duplicate_count}  → skipped")
    print(f"  Warnings  : {skipped_count}")
    print(f"  State file: {output_dir / STATE_FILE}")
    print()
    print(f"  NOTE: {SOURCE_DIR}/ was NOT modified.")
    print("=" * 56)

    if duplicate_log:
        print(f"\nDuplicate log ({duplicate_count}):")
        for entry in duplicate_log:
            print(entry)

    if warning_log:
        print(f"\nWarnings ({skipped_count}):")
        for w in warning_log:
            print(w)


def main():
    parser = argparse.ArgumentParser(
        description="Deduplicate feature request .md files for llm-wiki."
    )
    parser.add_argument(
        "--root",
        required=True,
        help="Path to llm-wiki project root (folder containing all_feature_request/ and raw/)."
    )
    parser.add_argument(
        "--force-full-scan",
        action="store_true",
        help="Ignore last_run timestamp and scan all files."
    )
    args = parser.parse_args()

    root = Path(args.root).resolve()
    if not root.exists():
        print(f"ERROR: Project root does not exist: {root}")
        return

    run_dedup(root, force_full_scan=args.force_full_scan)


if __name__ == "__main__":
    main()
