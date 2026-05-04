# Feature Request Ingest Skill

Orchestrates the full pipeline for processing new feature requests:
dedup → classify → update feature/platform pages → update index and log.

This skill coordinates the other skills in sequence. It does not do classification
itself — it calls `classify-requests` for that step.

## Trigger phrases

Use this skill when the user says:
- "ingest feature requests"
- "build the wiki"
- "update wiki pages"
- "run ingest"
- "process new requests"

## Inputs

- `raw/all_feature_request/` — incoming raw request files
- `raw/deduplicated/` — unique requests after dedup
- `raw/deduplicated/.dedup-state.json` — dedup state
- `raw/ingest-state.json` — tracks which deduplicated files have been ingested into the wiki
- `raw/socialpilot-feature-context.md` — product map for gap detection

## Outputs

- `wiki/requests/*.md` — updated or created by classify-requests skill
- `wiki/requests/index.md` — updated by classify-requests skill
- `wiki/features/*.md` — updated to reference request pages (not raw files)
- `wiki/platforms/*.md` — updated to reference request pages (not raw files)
- `wiki/index.md` — updated with any new pages
- `wiki/log.md` — append entry with date and what changed
- `raw/ingest-state.json` — updated with newly ingested files

## How Claude Should Run This

1. **Dedup step**: Run the dedup skill to copy unique files into `raw/deduplicated/`
   - Command: `python .claude/skills/feature-request-dedup/scripts/dedup.py --root .`
   - Note how many new unique files were added

2. **Find new files**: Read `raw/ingest-state.json` to identify files in `raw/deduplicated/`
   that are not yet in the ingested_files list

3. **Classify step**: For each new file, run the classify-requests skill to cluster it
   into the right `wiki/requests/*.md` page

4. **Update feature/platform pages**: For each request page touched in step 3,
   ensure it is referenced in the correct `wiki/features/*.md` and `wiki/platforms/*.md` pages
   - Feature and platform pages list sub-themes in a table, linking to request pages
   - Never link feature/platform pages directly to raw files
   - If a new feature area or platform is needed, create the page

5. **Update `wiki/index.md`**: Add rows for any new request, feature, or platform pages

6. **Append to `wiki/log.md`**: Record date, files processed, pages created/updated

7. **Save `raw/ingest-state.json`**: Add all newly processed files to ingested_files

## Feature Page Format

```markdown
# Feature Area Name

**Summary**: One to two sentences describing this feature area.
**Product**: SocialPilot (Social Media Management)
**Last updated**: YYYY-MM-DD

---

## Granular Requests

| Sub-theme | Demand | Request page |
|---|---|---|
| Best time to post | 3 | [[requests/best-time-to-post]] |
| Bulk upload | 4 | [[requests/bulk-upload]] |

## Related pages

- [[platforms/platform-name]]
- [[requests/sub-theme]]
```

## Platform Page Format

```markdown
# Platform Name

**Summary**: One to two sentences describing this platform's request landscape.
**Product**: SocialPilot (Social Media Management)
**Last updated**: YYYY-MM-DD

---

## Granular Requests

| Sub-theme | Demand | Request page |
|---|---|---|
| Stories scheduling | 4 | [[requests/instagram-stories]] |

## Related pages

- [[features/feature-area]]
- [[requests/sub-theme]]
```

## Index Format

```markdown
# Wiki Index

**Last updated**: YYYY-MM-DD

## Platforms

| Platform | Total requests | Page |
|---|---|---|
| Instagram | 18 | [[platforms/instagram]] |

## Feature Areas

| Feature area | Total requests | Page |
|---|---|---|
| Publishing & Scheduling | 14 | [[features/publishing-and-scheduling]] |

## Granular Requests

| Sub-theme | Demand | Feature area | Page |
|---|---|---|---|
| Bulk upload | 4 | Publishing & Scheduling | [[requests/bulk-upload]] |
```

## State File Format

```json
{
  "last_run": "2026-04-28T00:00:00Z",
  "ingested_files": ["file1.md", "file2.md"]
}
```

## Rules

- Never modify anything in `raw/` except `raw/ingest-state.json`
- Feature/platform pages must reference request pages, never raw files directly
- Always update both `wiki/index.md` and `wiki/log.md` after ingesting
- New feature areas and platforms can be created freely — open taxonomy
- If a file has no title, skip it and log a warning
