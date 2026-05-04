---
name: feature-request-dedup
description: >
  Deduplicate feature request .md files in the all_feature_request/ folder.
  Compares new files against already-processed unique requests using a hash of
  the H1 title and problem description. Copies only unique files into
  raw/deduplicated/ — which serves as the clean, trusted source of truth for
  the project. Only scans files newer than the last run — does not reprocess
  old files. Use this skill whenever the user says things like "run dedup",
  "deduplicate feature requests", "process new feature requests",
  "check for duplicate requests", or "clean up feature requests".
---

# Feature Request Deduplication Skill

Removes duplicate feature request `.md` files from `all_feature_request/`.
Two files are duplicates when they share the same H1 title AND the same
problem description — Sub-category and all other metadata are ignored.

Unique files are copied into `raw/deduplicated/`, which is the clean source
of truth consumed by the rest of the project.

## Project Structure

```
llm-wiki/
├── CLAUDE.md
├── raw/                          ← curated source of truth
│   ├── socialpilot-feature-context.md
│   └── deduplicated/             ← unique feature requests land here (auto-created)
│       └── .dedup-state.json     ← state file lives here
├── wiki/
└── all_feature_request/          ← incoming requests, read-only, never modified
    └── <title> <uuid>.md
```

## Dedup Key

SHA256 of: `normalize(H1 title) + "||" + normalize(problem description)`
where `normalize()` = strip + lowercase + collapse whitespace.

Sub-category and all other metadata fields are intentionally ignored.

## How to Run

Always use the bundled script:

```bash
python .claude/skills/feature-request-dedup/scripts/dedup.py --root .
```

For a full rescan (ignore last run date):

```bash
python .claude/skills/feature-request-dedup/scripts/dedup.py --root . --force-full-scan
```

The script will:
1. Load `.dedup-state.json` from `raw/deduplicated/` (or start fresh)
2. Scan `all_feature_request/` for `.md` files modified after `last_run`
3. For each new file: extract title + description → compute hash
4. If hash is new → copy to `raw/deduplicated/`, record hash
5. If hash is seen → skip silently, log it
6. Save updated state file and print a summary

## After Running

Report to the user:
- How many files were scanned
- How many unique files were copied
- How many duplicates were skipped
- Confirm `all_feature_request/` was not modified

## Edge Cases

- **First run**: `last_run` is null → scans ALL files in `all_feature_request/`
- **Missing title or description**: skip with a warning, don't copy or mark as duplicate
- **No new files since last run**: report cleanly and exit
- **Name collision in output folder**: skip copy, log a warning, do not overwrite
