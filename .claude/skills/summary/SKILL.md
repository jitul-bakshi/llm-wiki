---
name: summary
description: >
  LLM step that synthesises the PM-facing narrative for the Wiki Index and
  Summary sub-pages under both the Feature Request Database and the Platform
  Request Database in Notion. Reads the snapshot JSON produced by
  `code/summary.py fetch` (full Feature and Platform taxonomies with demand
  counts, plus the SocialPilot product context), and writes a JSON file of
  page block content for `code/summary.py commit` to apply. This skill never
  calls the Notion API directly. Use this skill when the user says
  "summary", "regenerate summary", "update summary", "wiki summary",
  "what are the top requests", or after `code/summary.py fetch` has been run.
---

# Summary Skill

LLM step in the summary pipeline for the Notion-based llm-wiki.

## Where this fits

```
DB: Feature Request Database  +  DB: Platforms  (with demand counts)
        ↓  code/summary.py fetch  →  code/summary-fetch.json
        ↓  THIS SKILL             →  code/summary-pages.json
        ↓  code/summary.py commit →  Notion writes
Wiki/Feature Request Database/Index + Summary
Wiki/Platform Request Database/Index + Summary
```

Demand counts are exact rollups from Notion. Never estimate.

## Trigger phrases

- "summary"
- "regenerate summary"
- "update summary"
- "generate summary"
- "wiki summary"
- "what are the top requests"

## Inputs

`code/summary-fetch.json`, written by `code/summary.py fetch`. Shape:

```json
{
  "fetched_at": "2026-05-04T12:00:00Z",
  "socialpilot_context": "<full product map markdown>",
  "feature_taxonomy": [
    {
      "id": "<feature-row-id>",
      "name": "Publishing & Scheduling",
      "summary": "<optional>",
      "sub_features": [
        {
          "id": "<sub-feature-row-id>",
          "name": "Bulk upload",
          "summary": "<optional>",
          "granular_requests": [
            {
              "id": "<granular-row-id>",
              "name": "CSV bulk scheduling",
              "summary": "Import a CSV to schedule many posts at once.",
              "demand_count": 4,
              "demanded_by": [
                {
                  "raw_id": "<raw-row-id>",
                  "raw_name": "<verbatim title>",
                  "email": "user@example.com",
                  "plan": "Agency",
                  "date": "2024-08-12"
                }
              ],
              "platforms": ["Instagram", "Facebook"]
            }
          ]
        }
      ]
    }
  ],
  "platform_taxonomy": [
    {
      "id": "<platform-row-id>",
      "name": "Instagram",
      "platform_requests": [
        {
          "id": "<platform-request-row-id>",
          "name": "Instagram Stories scheduling",
          "summary": "Schedule Instagram Stories from the composer.",
          "demand_count": 4,
          "granular_request_id": "<granular-row-id or null>",
          "demanded_by": [
            {
              "raw_id": "<raw-row-id>",
              "raw_name": "<verbatim title>",
              "email": "user@example.com",
              "plan": "Professional",
              "date": "2024-09-01"
            }
          ]
        }
      ]
    }
  ]
}
```

## Output

`code/summary-pages.json` — block content for four Notion sub-pages. Shape:

```json
{
  "rendered_at": "2026-05-04T12:45:00Z",
  "pages": {
    "feature_request_db_index": {
      "page_id": "<from notion-state.json>",
      "blocks": [/* Notion block JSON */]
    },
    "feature_request_db_summary": {
      "page_id": "<from notion-state.json>",
      "blocks": [/* Notion block JSON */]
    },
    "platform_request_index": {
      "page_id": "<from notion-state.json>",
      "blocks": [/* Notion block JSON */]
    },
    "platform_request_summary": {
      "page_id": "<from notion-state.json>",
      "blocks": [/* Notion block JSON */]
    }
  }
}
```

Page IDs come from the input JSON (the fetch step injects them from
`code/notion-state.json`). Use them as given.

## What goes on each page

### Feature Request Database / Index

A ranked, scannable index. Pure structure, no narrative.

- Page heading: "Feature Request Index"
- Subheading line: total Granular Requests, total demand (sum of all
  `demand_count`), last updated date.
- One ranked table sorted by `demand_count` descending. Columns:
  Rank, Granular Request, Sub-feature, Feature, Demand, Platforms.
- Group rows visually by Feature using `heading_2` blocks if helpful, but
  only if it improves scannability.

### Feature Request Database / Summary

PM-facing prioritisation report grounded in exact demand counts.

Required sections:

1. **Executive Summary** (2–3 sentences) — the single most important
   takeaway. Name the top 2–3 Granular Requests with their demand counts.
   Flag whether they are confirmed product gaps (capability not described
   in the SocialPilot context).
2. **Top Granular Requests** — ranked table of every row with
   `demand_count >= 2`. Columns: Rank, Granular Request, Feature,
   Platforms touched, Demand, Product gap?, Sample user voice.
3. **Feature Area Breakdown** — for each Feature: total demand (sum of
   demand counts of its Granular Requests), top 3 Granular Requests, plan
   distribution one-liner, confirmed gaps.
4. **Product Gaps** — Granular Requests with demand whose capability is
   absent from the SocialPilot context. Table: Gap, Demand, Granular
   Request, Example request title.
5. **Plan Distribution Insights** — which subscription plans are loudest
   across the highest-demand Granular Requests. Plan-name appears verbatim
   from the Raw rows.
6. **Recommendations** — 5 actionable items for the product team. Each one
   names a Granular Request, its demand count, gap status, and rationale.

### Platform Request Database / Index

Same shape as the Feature Index but scoped to platforms.

- Page heading: "Platform Request Index"
- Subheading: total Platforms, total Platform-Requests, total demand,
  last updated date.
- Ranked table sorted by `demand_count` descending. Columns: Rank,
  Platform-Request, Platform, Demand, Cross-linked Granular Request.

### Platform Request Database / Summary

PM-facing report scoped to platforms. Required sections:

1. **Executive Summary** — top 2–3 Platform-Requests, their demand counts,
   gap status.
2. **Per-Platform Breakdown** — for each Platform: total demand, top 3
   Platform-Requests, gaps, notes about plan distribution.
3. **Cross-Dimensional Signals** — Platform-Requests that have a non-null
   `granular_request_id`. These are the strongest priority signals because
   demand has been confirmed from both the feature and platform angles.
4. **New Platform Demand** — Platforms whose name is not in the SocialPilot
   context (i.e. integrations not currently supported). Ranked by total
   demand from their Platform-Requests.
5. **Recommendations** — 5 actionable platform-scoped items.

## Synthesis rules

- **Demand counts are exact**. Use `demand_count` directly. Never round,
  estimate, or sum across cross-listed rows.
- **Cite specific rows**. Every claim about demand must name a Granular
  Request or Platform-Request. No vague summaries.
- **Product gap = capability absent from `socialpilot_context`**. Check by
  reading the context for the capability name and synonyms. If the
  capability is described in the context (even partially), it is not a gap.
- **Plain language**. No marketing copy. No hype words. Short sentences.
- **Sample user voice** in tables: pick one Raw row from `demanded_by`,
  use its `raw_name` as the quote. Truncate to <80 chars with an ellipsis.
- **Cross-link sparingly**. The two databases live in Notion. Use Notion
  page mentions where helpful, but don't spam.

## Block-rendering rules

The output blocks must be valid Notion API block JSON. Use:

- `heading_1`, `heading_2`, `heading_3` for structure
- `paragraph` for prose
- `table` + `table_row` for ranked tables
- `bulleted_list_item` for lists
- `divider` between major sections
- `mention` of the page id when cross-linking inside the four pages

Each `rich_text` element must be ≤ 2000 chars. Split long paragraphs into
multiple blocks if needed.

## How to run

1. Read `code/summary-fetch.json` fully.
2. Compute the four pages in order:
   Feature Index → Feature Summary → Platform Index → Platform Summary.
3. Write `code/summary-pages.json`.
4. Print a short summary: how many Granular Requests ranked, how many
   gaps identified, how many platforms covered.
5. Tell the user to run `python3 code/summary.py commit` next.

## Rules

- Never write to Notion. The commit script does that.
- Never modify Raw rows or DB schema rows.
- Demand counts come from `demand_count` only — never estimate.
- Every section must cite specific Granular Request or Platform-Request
  names; no vague generalities.
- Page block content must follow the Notion Templates conventions for
  headings and tables (see Templates page in Notion).
- Write only `code/summary-pages.json` and stop.
