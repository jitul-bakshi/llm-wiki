# Classify Requests Skill

Clusters deduplicated feature request files into granular sub-theme pages
under `wiki/requests/`. Each sub-theme page tracks all users who demanded
that capability, with full context: email, plan, date, and a link to the
raw file.

This skill is called by the ingest skill after dedup, but can also be run
standalone to re-classify existing files or backfill the requests/ layer.

## Trigger phrases

Use this skill when the user says:
- "classify requests"
- "cluster requests"
- "build request pages"
- "run classify"
- "backfill requests"
- "re-classify"

## Inputs

- `raw/deduplicated/*.md` — unique feature request files
- `wiki/requests/index.md` — existing sub-theme index (to match against)
- `wiki/requests/*.md` — existing sub-theme pages (to append to)
- `raw/socialpilot-feature-context.md` — product context for labelling

## Outputs

- `wiki/requests/<sub-theme>.md` — created or updated with new user rows
- `wiki/requests/index.md` — updated with new sub-themes or updated demand counts

## Taxonomy rules

The taxonomy is **open**. New sub-theme pages are created freely whenever a
request does not fit an existing cluster. Never force-fit.

**Matching rule**: A request matches an existing sub-theme if the core user
need is the same — even if the wording is different.
- "Can we schedule posts in bulk via CSV?" and "Excel import for bulk scheduling"
  → same sub-theme: `bulk-upload`
- "Add 2FA" and "Two-step login via SMS" → same sub-theme: `two-factor-authentication`

**Splitting rule**: When in doubt, create a new page. Over-splitting is cheaper
to fix than mis-clustering. Use a descriptive slug (e.g. `instagram-reels-scheduling`,
not just `reels`).

**Naming convention**: Slug = lowercase, hyphens, product-aligned
(e.g. `best-time-to-post.md`, `link-in-bio.md`, `instagram-stories.md`)

## How Claude Should Run This

### For a single new file:

1. Read the file fully — extract: H1 title, problem description, Email,
   Plan name, Conversion Date
2. Read `wiki/requests/index.md` to see all existing sub-themes
3. Decide: does this match an existing sub-theme?
   - **Match** → open that `wiki/requests/<sub-theme>.md`, append a new row
     to the user table, increment demand count in the page header and in
     `wiki/requests/index.md`
   - **No match** → create a new `wiki/requests/<sub-theme>.md` page (see
     format below), add a new row to `wiki/requests/index.md`
4. Do not update feature/platform pages here — the ingest skill handles that

### For a batch / backfill run:

1. Read `wiki/requests/index.md` to load all existing sub-themes into context
2. Process files in batches — after every 10 files, write intermediate state
   so progress is not lost if the session ends
3. After all files are processed, sort `wiki/requests/index.md` by demand
   count descending and rewrite it

## Request Page Format

```markdown
# Sub-theme Name

**Summary**: One sentence describing the shared user need.
**Demand count**: N
**Feature area**: [[features/feature-area]]
**Platforms affected**: Instagram, YouTube, ... (or "All")
**Last updated**: YYYY-MM-DD

---

## What users are asking for

One short paragraph synthesising the shared need across all requests below.

## Users who requested this

| # | Request title | Date | Email | Plan | Raw file |
|---|---|---|---|---|---|
| 1 | [Exact verbatim H1 title](../../../raw/deduplicated/filename.md) | YYYY-MM-DD | user@example.com | Plan Name | [link](../../../raw/deduplicated/filename.md) |
| 2 | ... | | | | |

## Related pages

- [[features/feature-area]]
- [[platforms/platform-name]]
- [[requests/related-sub-theme]]
```

**Important**: The request title in the table must be the exact verbatim H1
from the raw source file — no paraphrasing, no shortening.

## Index Format

```markdown
# Granular Requests Index

**Last updated**: YYYY-MM-DD
**Total sub-themes**: N
**Total demand (all requests)**: N

| Rank | Sub-theme | Demand | Feature area | Platforms | Page |
|---|---|---|---|---|---|
| 1 | Bulk upload / CSV scheduling | 4 | Publishing & Scheduling | All | [[requests/bulk-upload]] |
| 2 | Best time to post | 3 | Publishing & Scheduling | Instagram, Facebook | [[requests/best-time-to-post]] |
```

Sorted by demand count descending. Re-sort after every batch run.

## Edge cases

- **Missing Email/Plan/Date**: Insert `—` in that cell, still add the row
- **File with no H1 title**: Skip with a warning, do not classify
- **Request spans multiple sub-themes**: Add the user row to each matching
  sub-theme page (count it once per page, but note it may be counted in
  multiple sub-themes — the summary skill deduplicates totals)
- **Ambiguous match**: Create a new page; note the ambiguity in the summary
  field so a future reviewer can merge if appropriate

## Rules

- Never modify anything in `raw/` (read-only)
- Demand count in the page header must equal the number of rows in the user table
- Sub-theme slugs must be lowercase with hyphens
- New sub-themes are always welcome — open taxonomy
- Do not update feature/platform pages — that is the ingest skill's job
