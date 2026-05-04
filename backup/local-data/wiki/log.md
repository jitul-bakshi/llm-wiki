# Wiki Log

Append-only record of all operations.

---

## 2026-04-27 — Full wiki rebuild (two-dimensional structure)

**Operation**: Complete rebuild of wiki from scratch.

**Source**: raw/deduplicated/ (135 unique feature requests)

**What changed**:
- Deleted old flat category structure (22 pages with incomplete descriptions).
- Created new two-dimensional structure: 8 platform pages + 15 feature pages.
- Each request includes full title + full problem description + source file link.
- Requests cross-linked: a single request appears on all relevant platform and feature pages.
- Created wiki/index.md with request counts for each page.

**Platform pages created**:
- platforms/instagram.md (15 requests)
- platforms/youtube.md (11 requests)
- platforms/facebook.md (9 requests)
- platforms/twitter-x.md (8 requests)
- platforms/linkedin.md (6 requests)
- platforms/tiktok.md (3 requests)
- platforms/pinterest.md (2 requests)
- platforms/google-business-profile.md (2 requests)

**Feature pages created**:
- features/publishing-and-scheduling.md (14 requests)
- features/collaboration-and-approvals.md (13 requests)
- features/analytics-and-reporting.md (11 requests)
- features/post-management.md (11 requests)
- features/new-platform-requests.md (11 requests)
- features/content-library.md (9 requests)
- features/content-calendar.md (7 requests)
- features/security.md (6 requests)
- features/ui-and-navigation.md (5 requests)
- features/social-inbox.md (4 requests)
- features/media-and-image-editing.md (4 requests)
- features/ai-pilot.md (3 requests)
- features/ads-and-boosting.md (2 requests)
- features/notifications.md (1 request)
- features/white-label.md (1 request)

---

## 2026-04-29 — Granular requests layer built (classify-requests backfill)

**Operation**: One-time backfill of all 135 deduplicated raw files into granular sub-theme pages under wiki/requests/.

**Source**: raw/deduplicated/ (all 135 files read bottom-up)

**What changed**:
- Created wiki/requests/index.md — ranked table of 92 sub-themes by demand count.
- Created 92 wiki/requests/*.md pages covering all identified sub-themes.
- Demand counts: 1 sub-theme at demand 8, 1 at demand 7, 6 at demand 4, 1 at demand 3 (updated to 4 with backfill), 20 at demand 2, 64 at demand 1.
- Updated client-approval-workflow.md from demand 3 → 4 (one file missed in initial pass).
- Multi-request files cross-listed in multiple sub-theme pages with notes.
- 1 raw file (calendar filter persistence) could not be read — filename encoding issue.
- 1 raw file confirmed as pure support request (service cancellation) — not classified.
- Skills updated: CLAUDE.md, classify-requests skill, ingest skill, summary skill to reflect three-layer architecture.

**Sub-themes at demand 2+**:
two-factor-authentication (8), youtube-channel-integration (7), hashtag-collections (4), instagram-stories-scheduling (4), whatsapp-integration (4), wordpress-integration (4), extended-analytics-date-range (4), client-approval-workflow (4), queue-randomize-shuffle (2), best-time-to-post (2), mentions-tagging-in-scheduler (2), instagram-collaboration-posts (2), youtube-shorts (2), custom-video-thumbnail (2), multi-account-combined-report (2), custom-report-builder (2), team-edit-permissions (2), draft-navigation-ux (2), twitter-threads (2), national-days-events-overlay (2), linkedin-pdf-upload (2), mastodon-integration (2), composer-text-box-size (2), instagram-post-image-limit (2), carousel-posts (2), tiktok-direct-publish (2), image-upload-size-limit (2), auto-publish-vs-mobile-reminder (2)

---

## 2026-04-27 — Summary report generated

**Operation**: Ran feature-request-summary skill on full wiki.

**What changed**:
- Created wiki/summary.md — PM-facing prioritization report.
- Covers: top 18 feature themes, full platform breakdown (8 platforms), full feature area breakdown (15 areas), 12 product gap callouts, 10 cross-dimensional signals, new platform demand table, and 5 ranked recommendations.

---

## 2026-04-27 — Deduplication run

**Operation**: Ran feature-request-dedup skill on raw/all_feature_requests/.

**What changed**:
- Processed 255 raw files.
- Identified 135 unique requests (120 duplicates removed).
- Output written to raw/deduplicated/.
- State saved in raw/deduplicated/.dedup-state.json.
