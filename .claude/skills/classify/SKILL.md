---
name: classify
description: >
  LLM step in the classify pipeline. Reads the snapshot JSON produced by
  `code/classify.py fetch` (unclassified Raw rows + the current Feature and
  Platform taxonomies + the SocialPilot product context), decides the right
  Granular Request and 0..N Platform-Requests for each Raw row, and writes a
  verdict JSON. `code/classify.py commit` then applies the verdict to Notion.
  This skill never calls the Notion API directly. Use this skill when the
  user says "classify", "classify requests", "run classify", "cluster
  requests", or after `code/classify.py fetch` has been run.
---

# Classify Skill

LLM step in the classify pipeline for the Notion-based llm-wiki.

## Where this fits

```
DB: Deduplicated Requests (Raw, Status=Unique, no Granular Request yet)
        ↓  code/classify.py fetch  →  code/classify-fetch.json
        ↓  THIS SKILL              →  code/classify-verdict.json
        ↓  code/classify.py commit →  Notion writes
DB: Feature Request Database  +  DB: Platforms  (rows linked to Raw)
```

Mirror and dedup are deterministic and have no skill. Classify is the only
ingest stage that needs LLM judgement.

## Trigger phrases

- "classify"
- "classify requests"
- "run classify"
- "cluster requests"
- "classify the dedup'd rows"

## Inputs

`code/classify-fetch.json`, written by `code/classify.py fetch`. Shape:

```json
{
  "fetched_at": "2026-05-04T12:00:00Z",
  "socialpilot_context": "<full product map markdown>",
  "raw_rows": [
    {
      "id": "<notion-page-id>",
      "name": "<verbatim H1 from the source row>",
      "body": "<full request body>",
      "email": "user@example.com",
      "plan": "Agency",
      "date": "2024-08-12"
    }
  ],
  "taxonomy": {
    "features": [
      {
        "id": "<feature-row-id>",
        "name": "Publishing & Scheduling",
        "type": "Feature",
        "sub_features": [
          {
            "id": "<sub-feature-row-id>",
            "name": "Bulk upload",
            "type": "Sub-feature",
            "granular_requests": [
              {
                "id": "<granular-row-id>",
                "name": "CSV bulk scheduling",
                "summary": "Import a CSV to schedule many posts at once.",
                "demand_count": 4
              }
            ]
          }
        ]
      }
    ],
    "platforms": [
      {
        "id": "<platform-row-id>",
        "name": "Instagram",
        "type": "Platform",
        "platform_requests": [
          {
            "id": "<platform-request-row-id>",
            "name": "Instagram Stories scheduling",
            "summary": "Schedule Instagram Stories from the composer.",
            "granular_request_id": "<granular-row-id or null>",
            "demand_count": 4
          }
        ]
      }
    ]
  }
}
```

## Output

`code/classify-verdict.json` — one entry per row in `raw_rows`. Shape:

```json
{
  "decided_at": "2026-05-04T12:34:00Z",
  "verdicts": [
    {
      "raw_id": "<from input>",
      "raw_name": "<from input, for human-readable commit logs>",
      "granular_request": {
        "match": "existing",
        "id": "<existing granular-row-id>"
      },
      "platform_requests": []
    },
    {
      "raw_id": "<from input>",
      "raw_name": "<from input>",
      "granular_request": {
        "match": "new",
        "name": "Two-factor authentication",
        "summary": "Add 2FA login for the SocialPilot account.",
        "sub_feature": {
          "match": "new",
          "name": "Two-factor authentication",
          "feature": {
            "match": "existing",
            "id": "<existing feature-row-id for Security>"
          }
        }
      },
      "platform_requests": []
    },
    {
      "raw_id": "<from input>",
      "raw_name": "<from input>",
      "granular_request": {
        "match": "existing",
        "id": "<existing granular-row-id for Stories scheduling>"
      },
      "platform_requests": [
        {
          "match": "existing",
          "id": "<existing platform-request-row-id>"
        },
        {
          "match": "new",
          "name": "Instagram Stories scheduling",
          "summary": "Schedule Instagram Stories from the composer.",
          "platform": {
            "match": "existing",
            "id": "<existing platform-row-id for Instagram>"
          }
        },
        {
          "match": "new",
          "name": "Vero scheduling",
          "summary": "Schedule posts to Vero from SocialPilot.",
          "platform": {
            "match": "new",
            "name": "Vero",
            "summary": "Vero social network."
          }
        }
      ]
    }
  ]
}
```

Every verdict must reference each existing-id by an id that actually appears
in `taxonomy`. Do not invent IDs. The commit script auto-cross-links any
new Platform-Request to the verdict's chosen Granular Request — you do not
need to repeat the granular id inside the platform-request entry.

## Decision rules

### Granular Request (exactly one per Raw row)

1. **Match an existing Granular Request** if the core user need is the same
   as one already in `taxonomy.features[].sub_features[].granular_requests[]`,
   even if the wording differs. Examples:
   - "Bulk schedule via Excel" → existing `CSV bulk scheduling`
   - "Two-step login" → existing `Two-factor authentication`
2. **Create a new Granular Request** when no existing row captures the need.
   - `name` = short canonical capability name (e.g. `Carousel posts`,
     `Best time to post`). NOT the verbatim source title — that lives on
     the Raw row. The Templates page in Notion defines the exact shape;
     follow that convention.
   - `summary` = one plain-language sentence describing the shared need.
3. **Pick the Sub-feature** the same way: match an existing one if the new
   Granular Request fits, else create a new Sub-feature row. A Sub-feature
   is a thin grouping above one or more Granular Requests in the same area.
4. **Pick the Feature** the same way (top-level area). Reuse existing
   Features aggressively — these are broad areas like
   `Publishing & Scheduling`, `Analytics & Reporting`, `Security`,
   `Collaboration & Approvals`. New Features are rare; only create one when
   nothing fits.

### Platform-Requests (zero or more per Raw row)

1. Add a Platform-Request when the request specifically concerns one or
   more platforms (e.g. "Instagram Stories scheduling" → Instagram).
2. Leave the array empty when the request is platform-agnostic
   (e.g. 2FA login, dark mode, queue UX).
3. Match existing Platform-Request rows when the same platform-scoped need
   already exists. Otherwise create a new Platform-Request under the
   matching Platform (or create the Platform too, if missing).
4. When creating a new Platform-Request, you may set
   `granular_request` cross-link to the chosen Granular Request — this
   keeps the two hierarchies cross-referenced. The commit script will
   set the `Granular Request` relation property on the Platform-Request row.

### When in doubt

- Splitting is cheaper than mis-clustering: prefer creating a new Granular
  Request over force-fitting an existing one.
- Use the SocialPilot context to ground naming — call the capability what
  the product (or competing products) call it.
- Make Granular Request names short and capability-shaped. Save long
  user-voice descriptions for the `summary`.

## How to run

1. Read `code/classify-fetch.json` fully.
2. Read the SocialPilot context from the same file (`socialpilot_context`)
   for product grounding. Do not fetch anything else.
3. For each row in `raw_rows`, decide a verdict per the rules above.
4. Process in batches of ~25 rows. After each batch, write a partial
   verdict file so progress is not lost if the session ends.
5. After all rows are decided, write the full `code/classify-verdict.json`.
6. Print a short summary: how many existing matches, how many new
   Granular Requests, how many new Sub-features, how many new Features,
   how many new Platform-Requests, how many new Platforms.
7. Tell the user to run `python3 code/classify.py commit` next.

## Output rules

- Write only `code/classify-verdict.json`. Do not call the Notion API.
- Every existing-id in the verdict must come from `taxonomy` — do not invent.
- Every Raw row in `raw_rows` must have exactly one verdict.
- A verdict's `granular_request` must always be set (existing or new).
- `platform_requests` may be empty.
- Names follow the Notion Templates page conventions:
  - Granular Request `Name` = short capability name (NOT verbatim source title)
  - Platform-Request `Name` = platform-scoped capability name
  - `Summary` = one plain-language sentence
- Do not modify Raw row content. The commit step only sets relations and
  flips `Status=Classified`.

## Edge cases

- **Raw row demands two distinct capabilities** (e.g. "add 2FA AND give us
  dark mode"): pick the dominant one for the Granular Request relation.
  Do not split the row. Note in commit log so the human can review.
- **Request is unclear**: set `granular_request.match=new` with name
  `Unclear request — needs review` and `summary` = the user's quoted text.
  The human reviews these.
- **Multiple platforms** (e.g. "schedule Reels on Instagram and TikTok"):
  emit one Platform-Request entry per platform.
- **Platform name in request not in taxonomy** (e.g. "add Vero"): create a
  new Platform-Request under a new Platform row.

## Rules

- Never write to Notion. The commit script does that.
- Never invent existing-ids. Use only ids in `taxonomy`.
- Granular Request and Platform-Request names follow the Templates page
  conventions in Notion, not the verbatim source-row titles.
- Write the verdict to `code/classify-verdict.json` (overwriting any
  prior verdict file). Print a summary. Stop.
