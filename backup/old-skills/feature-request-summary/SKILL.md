# Feature Request Summary Skill

Reads `wiki/requests/index.md` and all request, feature, and platform pages,
then produces `wiki/summary.md` — a detailed, PM-facing prioritization report
with accurate demand counts, user context, platform breakdowns, product gap
callouts, and cross-dimensional signals.

Run this after the wiki has been built with the three-layer structure
(wiki/requests/, wiki/features/, wiki/platforms/).

## Trigger phrases

Use this skill when the user says:
- "generate summary"
- "update summary"
- "what are the top feature requests"
- "run summary"
- "weekly summary"

## Inputs

- `wiki/requests/index.md` — ranked table of all sub-themes with demand counts (authoritative)
- `wiki/requests/*.md` — granular sub-theme pages with full user tables
- `wiki/features/*.md` — feature-area groupings
- `wiki/platforms/*.md` — platform groupings
- `raw/socialpilot-feature-context.md` — product map for gap detection

## Output

- `wiki/summary.md` — detailed PM prioritization report
- Append entry to `wiki/log.md`

## How Claude Should Run This

1. Read `wiki/requests/index.md` — this is the authoritative source for demand counts.
   Do not estimate or infer counts from feature/platform pages.
2. Read all pages under `wiki/requests/` for user context (emails, plans, problem descriptions)
3. Read all pages under `wiki/features/` and `wiki/platforms/` for cross-dimensional mapping
4. Read `raw/socialpilot-feature-context.md` to identify product gaps
5. Analyze:
   - Top sub-themes by demand count (from requests/index.md — counts are exact)
   - Platform hotspots (which platforms appear most across high-demand request pages)
   - Feature area hotspots (which feature areas aggregate the most demand)
   - Cross-dimensional signals (sub-themes that appear in both a platform AND a feature page)
   - Product gaps (sub-themes where the capability is absent from socialpilot-feature-context.md)
   - New platform demand (requests in features/new-platform-requests.md)
   - Plan distribution (which subscription tiers are loudest on each sub-theme)
6. Write `wiki/summary.md` using the format below
7. Append to `wiki/log.md`

## Summary Page Format

```markdown
# Feature Request Summary

**Last updated**: YYYY-MM-DD
**Total unique requests**: N
**Sub-themes tracked**: N
**Feature areas**: N
**Platforms tracked**: N

---

## Executive Summary

2–3 sentences on the single most important takeaway for a PM reading this.
Name the top 2–3 sub-themes, their demand counts, and whether they are
confirmed product gaps.

---

## Top Feature Themes (by demand)

Ranked by demand count from wiki/requests/index.md. Each row is one sub-theme.
Cross-listed requests are counted once.

| Rank | Sub-theme | Demand | Feature area | Platforms affected | Product gap? | Request page |
|------|-----------|--------|--------------|-------------------|--------------|--------------|
| 1 | Two-factor authentication | 8 | Security | All | ✅ Gap | [[requests/two-factor-authentication]] |
| 2 | ... | | | | | |

Include all sub-themes with 2+ demand.

---

## Platform Breakdown

For each platform: total demand (sum of request page counts for sub-themes
linked from this platform page), top 3 sub-themes, plan distribution notes,
and confirmed gaps.

### Instagram (N total demand)
- **Top sub-themes**: [[requests/instagram-stories]] (4), [[requests/instagram-reels]] (3), ...
- **Plan distribution**: Mostly Agency and Professional plans
- **Product gaps**: Stories scheduling, Reels scheduling

### YouTube (N total demand)
...

(repeat for all platforms)

---

## Feature Area Breakdown

For each feature area: total demand, top sub-themes ranked, cross-platform reach.

### Publishing & Scheduling (N total demand)

| Sub-theme | Demand | Page |
|---|---|---|
| Bulk upload | 4 | [[requests/bulk-upload]] |
| Best time to post | 3 | [[requests/best-time-to-post]] |

- **Cross-platform reach**: Instagram, YouTube, LinkedIn, TikTok

(repeat for all feature areas)

---

## Cross-Dimensional Signals

Sub-themes that appear in both a platform page AND a feature page are the
strongest priority signals — confirmed demand from two angles.

| Sub-theme | Platform | Feature area | Demand | Gap? |
|---|---|---|---|---|
| Instagram Stories scheduling | Instagram | Publishing & Scheduling | 4 | ✅ Gap |
| ...| | | | |

---

## Product Gaps

Sub-themes with confirmed demand that are absent from the current SocialPilot
product (based on raw/socialpilot-feature-context.md):

| Gap | Demand | Sub-theme page | Example request |
|---|---|---|---|
| Two-factor authentication | 8 | [[requests/two-factor-authentication]] | "Please add 2FA..." |

---

## New Platform Demand

Platforms not currently supported, ranked by integration request count:

| Platform | Demand | Notes |
|----------|--------|-------|
| WordPress | 4 | Blog post scheduling |
| WhatsApp | 3 | Business integration |

---

## Plan Distribution Insights

Which subscription tiers are generating the most requests, and for which themes.
Useful for prioritisation by customer segment.

| Plan tier | Top requested sub-themes |
|---|---|
| Agency | Bulk upload, White label, Collaboration |
| Professional | Best time to post, Analytics |

---

## Recommendations

Top 5 actionable items for the product team, each grounded in demand counts
and gap status:

1. **[Action]** — Demand: N | Gap: Yes/No | Rationale: ...
2. ...
```

## Rules

- Never modify platform, feature, or request wiki pages — only write `wiki/summary.md`
- Always append to `wiki/log.md` after running
- Demand counts must come from `wiki/requests/index.md` — never estimate
- Product gap = sub-theme capability not described in `raw/socialpilot-feature-context.md`
- Cross-dimensional signal = sub-theme appears on both a platform page AND a feature page
- Count each unique request only once in totals (a request may appear in multiple sub-themes
  but each raw file is one request)
- Include specific request page links in every section — no vague summaries
- New feature areas and platforms may have appeared since last run — check wiki/index.md
  for pages not yet reflected in the summary
