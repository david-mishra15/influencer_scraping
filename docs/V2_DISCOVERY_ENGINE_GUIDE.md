# Version 2 Discovery Engine — Guide

Version 2 is an **additive** release. Every V1 feature listed in the project brief (multi-page
YouTube discovery, PostgreSQL storage, duplicate prevention, queue-based processing, creator
enrichment, email extraction, lead scoring, quality filters, CSV export, REST API, Docker
deployment, Alembic migrations, Redis queue, daily quota management, pagination, creator metrics,
growth trend detection, activity scoring) is unchanged and continues to run exactly as documented
in [`HANDBOOK.md`](HANDBOOK.md) and [`QUALITY_SCORING_GUIDE.md`](QUALITY_SCORING_GUIDE.md). This
guide documents only what V2 adds on top.

1. [Why V2, and how it stays backward compatible](#1-why-v2-and-how-it-stays-backward-compatible)
2. [Architecture](#2-architecture)
3. [The 15 features, file by file](#3-the-15-features-file-by-file)
4. [Database schema](#4-database-schema)
5. [Configuration reference](#5-configuration-reference)
6. [Scoring formulas](#6-scoring-formulas)
7. [API changes](#7-api-changes)
8. [Developer guide](#8-developer-guide)
9. [Migration guide](#9-migration-guide)
10. [Testing](#10-testing)
11. [Future Version 3 recommendations](#11-future-version-3-recommendations)

---

## 1. Why V2, and how it stays backward compatible

V1's discovery quality problem was structural, not a filtering problem: searching YouTube for
*channels* matching a keyword surfaces a handful of well-optimized channel pages and misses the
long tail of creators who are actually active in a topic. V2 rebuilds discovery around *videos*
instead, adds a deep per-channel analysis stage, and replaces "mostly engagement" lead scoring with
a composite across health, authority, growth, activity, engagement and topic match.

**The compatibility mechanism is a single master switch:**

```python
# config/settings.py
discovery_v2_enabled: bool = False   # <- everything below is gated on this
```

With `DISCOVERY_V2_ENABLED` unset (or `false`), every V2 code path is inert:

* `YouTubeDiscoveryService` (channel search) is used, not `VideoFirstDiscoveryService`.
* `CreatorDiscoveryPipeline` (V1) is used, not `CreatorDiscoveryPipelineV2`.
* `KeywordExpansionService.expand("X")` returns `["X"]` — the seed only.
* `TopicClassificationService.classify(...)` returns an all-`None` result.
* No V2 column is ever written; new rows have V1's columns populated and every V2 column `NULL`.
* `LeadScoringService`/`QualityFilterService` (V1) keep computing `lead_score` exactly as before.

Four **sub-switches** (`discovery_video_first_enabled`, `keyword_expansion_enabled`,
`lead_score_v2_enabled`, `topic_classification_enabled`) let an operator adopt V2 incrementally
once the master switch is on, but none of them can turn on their feature while the master switch is
off — see `Settings.v2_video_first_active` / `v2_keyword_expansion_active` / `v2_lead_score_active`
/ `v2_topic_classification_active` in `config/settings.py`, which all read
`self.discovery_v2_enabled and self.<sub_switch>`. This is enforced by
`tests/test_v2_backward_compatibility.py::test_sub_switches_cannot_enable_v2_on_their_own`.

Every new quality gate (`MIN_HEALTH_SCORE`, `MIN_TOPIC_MATCH_SCORE`) defaults to `0`, following the
project's existing "`0` disables this filter" convention — so flipping the master switch on never
starts rejecting channels V1 would have kept, until an operator explicitly raises a threshold.

---

## 2. Architecture

```
Keyword
  │
  ▼
Keyword Expansion (Feature 2)         KeywordExpansionService
  │  "UPSC" -> ["UPSC", "UPSC preparation", "UPSC Hindi", "UPSC mentor", ...]
  ▼
Search Videos (Feature 1)             VideoFirstDiscoveryService.search_video_channel_ids
  │  type=video search, same 1 quota unit as a channel search
  ▼
Extract Channel IDs                   (channelId off each video's snippet)
  │
  ▼
Remove Duplicates                     VideoFirstDiscoveryService.collect_channel_ids
  │  de-duped within a page, across pages, across queries, and against
  │  channels the exclude-set already knows about
  ▼
Fetch Channel Details                 YouTubeDiscoveryService.fetch_channel_details (inherited)
  │  channels.list, statistics+snippet+contentDetails, 1 unit per <=50 IDs
  ▼
Eligibility Filter                    YouTubeDiscoveryService._format_channel (inherited)
  │  country + subscriber range -- unchanged from V1
  ▼
Quick Screen (Feature 12)             QuickScreenService
  │  free -- runs on data already fetched; rejects hopeless channels
  │  BEFORE the 2 quota units below are spent
  ▼
Fetch Latest Videos                   YouTubeDiscoveryService.fetch_latest_videos (inherited)
  │  playlistItems.list + videos.list, 2 units; now also surfaces
  │  title/description/likes/comments (free -- already paid for)
  ▼
Compute V1 Quality Metrics            QualityMetricsService (unchanged)
  │
  ▼
V1 Quality Filters                    QualityFilterService (unchanged)
  │
  ▼
Deep Analysis                         CreatorAnalysisService, composing:
  │    - VideoAnalysisService     (Feature 3: median/consistency/frequency/gaps/interaction)
  │    - CreatorFreshnessService  (Feature 8: recency windows + posting consistency)
  │    - ChannelHealthService     (Features 4 & 5: health score + fake-subscriber flag)
  │    - CreatorAuthorityService  (Feature 9: age/videos/views/stability)
  │    - TopicClassificationService (Features 6 & 7: primary/secondary/all topics)
  ▼
Topic Matching (Feature 11)            TopicClassificationService.topic_match_score(desired_topic)
  ▼
V2 Quality Gates                       HealthFilterService (health score, topic match)
  ▼
Lead Scoring (Feature 10)              LeadScoringServiceV2 (health+authority+growth+activity
  │                                     +engagement+topic match), or V1's LeadScoringService
  │                                     if LEAD_SCORE_V2_ENABLED is off
  ▼
Email Enrichment                       LeadEnrichmentService (unchanged) -- runs LAST, only for
  │                                     channels that survived every gate above
  ▼
Database                               CreatorRepository.upsert (unchanged upsert semantics,
                                        additive V2 columns)
```

This is the exact pipeline requested in the brief, implemented as
`services/creator_pipeline_v2.py::CreatorDiscoveryPipelineV2`, a subclass of V1's
`CreatorDiscoveryPipeline` that overrides only `_process_one`. Batching, per-channel error
isolation and the `PipelineOutcome` contract are inherited unchanged.

---

## 3. The 15 features, file by file

| # | Feature | Primary file(s) |
|---|---|---|
| 1 | Video-first discovery | `services/video_discovery.py` |
| 2 | Semantic keyword expansion | `services/keyword_expansion.py`, `config/discovery/keyword_expansion.json` |
| 3 | Video quality analysis | `services/video_analysis.py` (`VideoAnalysisService`) |
| 4 | Fake subscriber detection | `services/channel_health.py` |
| 5 | Channel health score | `services/channel_health.py` |
| 6 | Topic classification | `services/topic_classification.py`, `config/discovery/topics.json` |
| 7 | Multi-topic detection | `services/topic_classification.py` (`all_topics`) |
| 8 | Creator freshness | `services/video_analysis.py` (`CreatorFreshnessService`) |
| 9 | Creator authority | `services/creator_authority.py` |
| 10 | Improved lead score | `services/lead_scoring_v2.py` (`LeadScoringServiceV2`) |
| 11 | Topic matching | `services/topic_classification.py` (`topic_match_score`), `Settings.desired_topic` |
| 12 | Pipeline optimization | `services/lead_scoring_v2.py` (`QuickScreenService`), `services/creator_pipeline_v2.py` |
| 13 | Configuration | `config/settings.py` (all V2 settings) |
| 14 | Database migration | `alembic/versions/202607040009_add_v2_discovery_intelligence.py` |
| 15 | Documentation | this file |

`services/creator_analysis.py::CreatorAnalysisService` is the composition point that ties Features
3-9 and 11 together into one `CreatorAnalysis` object per channel, so the pipeline (and any future
caller) describes a channel with one set of numbers.

---

## 4. Database schema

Migration `202607040009` (revises `202607040008`, the last V1 migration) adds 24 columns to the
existing `creators` table. **No V1 column, index, constraint or enum is altered or dropped.** Every
added column is nullable or carries a `server_default`, so existing rows are valid with no backfill
and `SELECT *` against a pre-V2 row simply returns `NULL` for all of them.

| Column | Type | Feature | Notes |
|---|---|---|---|
| `median_views` | `INTEGER` | 3 | Robust to a single viral outlier, unlike `avg_views` |
| `view_consistency` | `FLOAT` | 3 | 0.0-1.0, `1 - coefficient of variation` |
| `upload_frequency_per_month` | `FLOAT` | 3 | Uploads per 30 days over the sample's span |
| `avg_upload_gap_days` | `FLOAT` | 3 | Mean days between consecutive uploads |
| `max_upload_gap_days` | `INTEGER` | 3 | Longest silence between uploads in the sample |
| `interaction_rate` | `FLOAT` | 3 | `(likes+comments)/views × 100`; viewer-relative, fraud-resistant |
| `health_score` | `INTEGER` | 5 | 0-100, independent of `lead_score` |
| `subscriber_view_ratio` | `FLOAT` | 4 | `avg_views / subscriber_count` |
| `is_suspected_fake_subscribers` | `BOOLEAN` | 4 | `NOT NULL DEFAULT false` |
| `primary_topic` | `VARCHAR(120)` | 6 | |
| `secondary_topic` | `VARCHAR(120)` | 6 | |
| `topic_confidence` | `FLOAT` | 6 | 0.0-1.0, primary topic's share of topical evidence |
| `all_topics` | `TEXT` | 7 | Comma-separated topic labels |
| `topic_match_score` | `FLOAT` | 11 | 0-100 vs. `DESIRED_TOPIC`; `NULL` when no topic targeted |
| `uploads_last_30_days` | `INTEGER` | 8 | |
| `uploads_last_365_days` | `INTEGER` | 8 | |
| `posting_consistency` | `FLOAT` | 8 | 0.0-1.0, regularity of the posting schedule |
| `freshness_score` | `INTEGER` | 8 | 0-100 |
| `channel_age_years` | `FLOAT` | 9 | |
| `avg_views_lifetime` | `INTEGER` | 9 | `total_view_count / video_count` |
| `view_stability` | `FLOAT` | 9 | 0.0-1.0, how close recent performance is to the lifetime average |
| `authority_score` | `INTEGER` | 9 | 0-100 |
| `lead_score_version` | `INTEGER` | 10 | `NOT NULL DEFAULT 1` — `1` = V1 formula, `2` = V2 formula |
| `discovery_source` | `VARCHAR(40)` | 1 | `"video_search"` or `"channel_search"` |

`uploads_last_90_days` and `last_upload_days` (V1 columns) are intentionally **not** duplicated —
`CreatorFreshnessService` recomputes the same window for internal consistency with the other
freshness numbers, but the persisted values still come from the V1 `QualityMetricsService`, so
there is exactly one writer per column. Likewise `video_count`/`view_count` (V1) already cover
"total videos"/"total views" for Feature 9.

Six new `CHECK` constraints bound the 0-100 and 0-1 score columns; seven new indexes
(`ix_creators_health_score`, `ix_creators_authority_score`, `ix_creators_freshness_score`,
`ix_creators_primary_topic`, `ix_creators_topic_match_score`,
`ix_creators_is_suspected_fake_subscribers`, `ix_creators_discovery_source`) support the new filters
in §7. See §9 for how to run it.

---

## 5. Configuration reference

All V2 configuration lives in `config/settings.py` and is overridable via env vars (uppercase of
the field name), exactly like every existing setting. New JSON config files
(`config/discovery/keyword_expansion.json`, `config/discovery/topics.json`) follow the existing
`config/discovery/*.json` pattern.

### Master and sub-switches

| Setting | Default | Meaning |
|---|---|---|
| `DISCOVERY_V2_ENABLED` | `false` | Master switch. Everything else in this section is inert while this is `false`. |
| `DISCOVERY_VIDEO_FIRST_ENABLED` | `true` | Feature 1, once the master switch is on |
| `KEYWORD_EXPANSION_ENABLED` | `true` | Feature 2, once the master switch is on |
| `LEAD_SCORE_V2_ENABLED` | `true` | Feature 10, once the master switch is on |

### Video-first discovery (Feature 1)

| Setting | Default |
|---|---|
| `VIDEO_SEARCH_MAX_RESULTS_PER_PAGE` | `50` |
| `VIDEO_SEARCH_MAX_PAGES_PER_QUERY` | `2` |
| `VIDEO_FIRST_MAX_CHANNELS_PER_RUN` | `200` |

### Keyword expansion (Feature 2)

| Setting | Default |
|---|---|
| `KEYWORD_EXPANSION_MAX_QUERIES` | `12` |
| `KEYWORD_EXPANSION_CONFIG_FILE` | `keyword_expansion.json` |

Edit `config/discovery/keyword_expansion.json` to retune `templates` (applied to every seed) and
`overrides` (curated queries for a specific seed, matched case-insensitively) without a code
change.

### Video analysis / freshness (Features 3, 8)

| Setting | Default |
|---|---|
| `VIDEO_ANALYSIS_SAMPLE_SIZE` | `30` |
| `FRESHNESS_RECENT_WINDOW_DAYS` | `30` |
| `FRESHNESS_MEDIUM_WINDOW_DAYS` | `90` |
| `FRESHNESS_LONG_WINDOW_DAYS` | `365` |

### Fake subscriber detection (Feature 4)

| Setting | Default |
|---|---|
| `FAKE_SUBSCRIBER_DETECTION_ENABLED` | `true` |
| `FAKE_SUBSCRIBER_MIN_SUBSCRIBERS` | `10,000` — floor below which a low ratio is "small", not "fake" |
| `FAKE_SUBSCRIBER_VIEW_RATIO_THRESHOLD` | `0.01` (1%) |
| `FAKE_SUBSCRIBER_HEALTH_CAP` | `20` |

### Channel health score (Feature 5)

| Setting | Default |
|---|---|
| `MIN_HEALTH_SCORE` | `0` (disabled) |
| `HEALTH_SCORE_WEIGHT_VIEW_CONSISTENCY` | `25` |
| `HEALTH_SCORE_WEIGHT_SUBSCRIBER_VIEW_RATIO` | `25` |
| `HEALTH_SCORE_WEIGHT_ACTIVITY` | `20` |
| `HEALTH_SCORE_WEIGHT_GROWTH` | `15` |
| `HEALTH_SCORE_WEIGHT_ENGAGEMENT` | `15` |
| `HEALTH_TARGET_SUBSCRIBER_VIEW_RATIO` | `0.10` |
| `HEALTH_TARGET_ENGAGEMENT_RATE` | `5.0` |

### Topic classification / matching (Features 6, 7, 11)

| Setting | Default |
|---|---|
| `TOPIC_CLASSIFICATION_ENABLED` | `true` |
| `TOPIC_TAXONOMY_FILE` | `topics.json` |
| `TOPIC_MIN_CONFIDENCE` | `0.10` |
| `TOPIC_SECONDARY_MIN_CONFIDENCE` | `0.10` |
| `TOPIC_MAX_TOPICS` | `5` |
| `DESIRED_TOPIC` | `""` (no targeting) |
| `MIN_TOPIC_MATCH_SCORE` | `0.0` (disabled) |

Edit `config/discovery/topics.json` to add, remove or retune topics (label, weight, `strong_terms`,
`terms`) without a code change.

### Creator authority (Feature 9)

| Setting | Default |
|---|---|
| `AUTHORITY_TARGET_CHANNEL_AGE_YEARS` | `5.0` |
| `AUTHORITY_TARGET_VIDEO_COUNT` | `200` |
| `AUTHORITY_TARGET_TOTAL_VIEWS` | `5,000,000` |
| `AUTHORITY_WEIGHT_CHANNEL_AGE` | `20` |
| `AUTHORITY_WEIGHT_VIDEO_COUNT` | `20` |
| `AUTHORITY_WEIGHT_TOTAL_VIEWS` | `25` |
| `AUTHORITY_WEIGHT_AVERAGE_VIEWS` | `20` |
| `AUTHORITY_WEIGHT_VIEW_STABILITY` | `15` |

### V2 lead score (Feature 10, default sum = 100)

| Setting | Default |
|---|---|
| `LEAD_SCORE_V2_WEIGHT_HEALTH` | `25` |
| `LEAD_SCORE_V2_WEIGHT_AUTHORITY` | `15` |
| `LEAD_SCORE_V2_WEIGHT_GROWTH` | `15` |
| `LEAD_SCORE_V2_WEIGHT_ACTIVITY` | `15` |
| `LEAD_SCORE_V2_WEIGHT_ENGAGEMENT` | `10` |
| `LEAD_SCORE_V2_WEIGHT_TOPIC_MATCH` | `20` — only applied when a desired topic is configured |

### Pipeline optimization (Feature 12)

| Setting | Default |
|---|---|
| `QUICK_SCREEN_ENABLED` | `true` |
| `QUICK_SCREEN_MIN_LIFETIME_AVG_VIEWS` | `100` |
| `QUICK_SCREEN_MIN_VIDEO_COUNT` | `3` |

---

## 6. Scoring formulas

### 6.1 Health score (0-100, Feature 5)

Five weighted 0-100 components, each normalized independently, combined the same way V1's lead
score already combines its components (`services/channel_health.py::ChannelHealthService`):

```
health_score = Σ(component × weight) / Σ(weight)
```

| Component | Formula | Weight |
|---|---|---|
| `view_consistency` | `view_consistency × 100` (50 if unmeasurable — < 2 videos) | 25 |
| `subscriber_view_ratio` | `min(100, subscriber_view_ratio / HEALTH_TARGET_SUBSCRIBER_VIEW_RATIO × 100)` | 25 |
| `activity` | `recency×0.6 + recent_upload_volume×0.4`, scaled to 100 | 20 |
| `growth` | growing=100, stable=70, declining=25, unknown=50 | 15 |
| `engagement` | `interaction_rate` scaled (preferred) else V1 `engagement_rate` scaled | 15 |

**Feature 4 (fake subscribers):** if `subscriber_count >= FAKE_SUBSCRIBER_MIN_SUBSCRIBERS` and
`subscriber_view_ratio < FAKE_SUBSCRIBER_VIEW_RATIO_THRESHOLD`, `is_suspected_fake_subscribers =
true` and the score is **capped** (not merely reduced) at `FAKE_SUBSCRIBER_HEALTH_CAP` (default
20). The spec's worked example — 45,000 subscribers, 200 average views
(`subscriber_view_ratio = 0.0044`) — is flagged and capped; see
`tests/test_channel_health.py::test_spec_example_45k_subscribers_with_200_average_views_is_flagged`.

### 6.2 Authority score (0-100, Feature 9)

```
authority_score = Σ(component × weight) / Σ(weight)
```

| Component | Formula | Weight |
|---|---|---|
| `channel_age` | `min(100, age_years / AUTHORITY_TARGET_CHANNEL_AGE_YEARS × 100)` | 20 |
| `video_count` | `min(100, video_count / AUTHORITY_TARGET_VIDEO_COUNT × 100)` | 20 |
| `total_views` | `min(100, total_views / AUTHORITY_TARGET_TOTAL_VIEWS × 100)` | 25 |
| `average_views` | lifetime avg views scaled against `MIN_AVERAGE_VIEWS × 10` | 20 |
| `view_stability` | `view_stability × 100` (0 if unmeasurable) | 15 |

`view_stability = 1 - |1 - min(ratio, 1/ratio)|` where `ratio = recent_avg_views /
avg_views_lifetime`, symmetric so a 2x spike and a 0.5x slump score identically — growth is already
credited by the V1 `growth_trend` dimension, so this deliberately does not double-count it.

### 6.3 Freshness score (0-100, Feature 8)

```
freshness_score = recency×50 + min(uploads_30/4, 1)×20 + min(uploads_90/12, 1)×15 + consistency×15
```

`recency = max(0, 1 - days_since_upload / MAX_LAST_UPLOAD_DAYS)`. `posting_consistency = 1 -
stdev(upload_gaps)/mean(upload_gaps)` (needs >= 3 uploads; `None` otherwise).

### 6.4 Topic classification (Features 6, 7)

Lexicon-based and fully deterministic — no model, no network call. For each taxonomy topic:

```
raw_score = (strong_term_hits×3 + ordinary_term_hits×1) over video text
          + 0.5 × (strong_term_hits×3 + ordinary_term_hits×1) over channel text
score = raw_score × topic.weight
confidence(topic) = score / Σ(all topic scores)
```

Video text (titles + first 500 chars of descriptions of the fetched sample) is weighted at 1.0;
channel title/description at 0.5, since it is written once while the video feed reflects what the
creator is doing *now* — the core requirement of Feature 6 (classify from actual output, not the
discovery keyword). `primary_topic`/`secondary_topic` are the top two by confidence;
`all_topics` (Feature 7) is every topic at or above `TOPIC_MIN_CONFIDENCE`, capped at
`TOPIC_MAX_TOPICS`. Term matching is whole-word (`(?<!\w)term(?!\w)`), so `"ias"` does not match
inside `"bias"`.

### 6.5 Topic match score (0-100, Feature 11)

```
topic_match_score = classification.confidence_for(DESIRED_TOPIC) × 100
```

`None` (not `0`) when no `desired_topic` is configured — "not applicable" must never be scored as
"zero match", or every creator would be penalized whenever targeting is off.

### 6.6 V2 lead score (0-100, Feature 10)

```
lead_score = Σ(component × weight) / Σ(weight)
```

| Component | Source | Weight |
|---|---|---|
| `health` | `health_score` | 25 |
| `authority` | `authority_score` | 15 |
| `growth` | growing=100/stable=60/declining=20/unknown=50 | 15 |
| `activity` | `freshness_score` | 15 |
| `engagement` | V1 `engagement_rate` scaled against `MIN_ENGAGEMENT_RATE × LEAD_SCORE_TARGET_MULTIPLIER` | 10 |
| `topic_match` | `topic_match_score` (only included when a desired topic is set) | 20 |

When `LEAD_SCORE_V2_ENABLED` (and the master switch) are off, `lead_score` is still computed by
V1's `LeadScoringService` exactly as before, and `lead_score_version` is stored as `1`.

---

## 7. API changes

All changes below are **additive**. Every existing query parameter, response field and status code
is unchanged; new ones are optional with defaults that reproduce V1 behaviour.

### `GET /youtube/search`

* New optional query param `desired_topic` (Feature 11), defaulting to `Settings.desired_topic`.
* When `DISCOVERY_V2_ENABLED=true`, this endpoint runs `CreatorDiscoveryPipelineV2` and (if
  `DISCOVERY_VIDEO_FIRST_ENABLED`) a video search instead of a channel search — same request/
  response contract, higher-quality results.
* Response objects gain: `lead_score_version`, `discovery_source`, `health_score`,
  `subscriber_view_ratio`, `is_suspected_fake_subscribers`, `authority_score`, `freshness_score`,
  `median_views`, `view_consistency`, `upload_frequency_per_month`, `interaction_rate`,
  `primary_topic`, `secondary_topic`, `topic_confidence`, `all_topics`, `topic_match_score`. All are
  `null` for a V1-discovered creator.

### `GET /api/v1/influencers`, `GET /api/v1/creators/search`

New optional filters: `min_health_score`, `min_authority_score`, `min_freshness_score`,
`primary_topic` (exact match), `topic` (matches primary/secondary/any detected topic),
`min_topic_match_score`, `exclude_suspected_fake_subscribers`, `discovery_source`. Omitting all of
them reproduces the exact V1 query.

### `GET/POST /api/v1/export/csv`

Same filters as above, plus `include_v2_columns` (default `false`). With it left `false` the export
is byte-for-byte the V1 contract (`CsvExportService.columns`, unchanged). Set it `true` to also get
every V2 column appended (`CreatorLeadExportService.export_v2`).

### `scripts/run_discovery.py`

New `--desired-topic "Online MBA"` flag (Feature 11), forwarded to the pipeline for that
invocation. Existing flags (`--generate-only`, `--run-only`, `--max-requests`, `--keyword`) are
unchanged; keyword expansion (Feature 2) is applied automatically to `--keyword` values at job
generation time when V2 is on, each expanded query becoming its own resumable
`DiscoverySearchJob` row.

---

## 8. Developer guide

**Adding a new topic** — edit `config/discovery/topics.json`, add
`{"topic_id": {"label": ..., "weight": 1.0, "strong_terms": [...], "terms": [...]}}`. No restart
logic needed beyond the process picking up the file; no code change, no migration.

**Adding a keyword expansion** — edit `config/discovery/keyword_expansion.json`. Add to
`templates` (applies to every keyword) or `overrides.<lowercased keyword>` (applies only to that
keyword, matched case-insensitively).

**Retuning a scoring weight** — every weight is a `Settings` field; set the corresponding env var.
No code change. Component weights do not need to sum to 100 — both `ChannelHealthService` and
`LeadScoringServiceV2` normalize by `Σweight`, so relative weight is what matters.

**Adding a new V2 scoring dimension** — write a new service under `services/`, add its fields to
`CreatorAnalysis`/`CreatorAnalysis.as_creator_fields()` in `services/creator_analysis.py`, add
matching nullable columns via a new Alembic migration (see §9), and add the field to
`schemas/creator.py`'s `CreatorBase`/`CreatorUpdate`. Do not touch `QualityMetricsService` or
`LeadScoringService` (V1) — V2 dimensions are added to `CreatorAnalysisService` and
`LeadScoringServiceV2`, which is how Feature 10 was built without modifying Feature 9's ancestor
(V1's `services/lead_scoring.py`).

**Running with V2 on locally**:

```bash
DISCOVERY_V2_ENABLED=true python -m scripts.run_discovery --keyword "UPSC" --max-requests 20
```

or via the API:

```bash
curl "http://localhost:8000/youtube/search?keyword=UPSC&desired_topic=UPSC"
```

(with `DISCOVERY_V2_ENABLED=true` set in the environment the API process reads).

---

## 9. Migration guide

```bash
# with the stack running (docker compose up -d)
docker compose exec api alembic upgrade head

# or locally against a configured DATABASE_URL
alembic upgrade head
```

This applies migration `202607040009` on top of `202607040008` — the current V1 head. It only adds
columns, constraints and indexes; it never touches existing data, so it is safe to run against a
production database with existing creators. Verify first with:

```bash
alembic upgrade 202607040008:202607040009 --sql   # preview the DDL without executing it
alembic current                                    # confirm it lands on 202607040009
```

**Rollback** (if ever needed): `alembic downgrade 202607040008` drops every V2 column, index and
constraint added above — nothing else.

**Enabling V2 after migrating**: set `DISCOVERY_V2_ENABLED=true` (see §5 for every other toggle).
Existing creators keep their V1 data and `NULL` V2 columns until they are re-discovered under V2 —
there is no backfill step, and none is required for the system to keep working.

---

## 10. Testing

```bash
python -m pytest -q                                   # full suite
python -m pytest -q tests/test_v2_backward_compatibility.py   # V1-untouched guarantees
python -m pytest -q tests/test_v2_migration.py                 # model <-> migration drift guard
python -m pytest -q tests/test_creator_pipeline_v2.py           # stage-ordering (Feature 12)
python -m pytest -q tests/test_channel_health.py tests/test_creator_authority.py \
    tests/test_topic_classification.py tests/test_video_analysis.py \
    tests/test_lead_scoring_v2.py tests/test_keyword_expansion.py tests/test_video_discovery.py
```

New test files, one per feature area:

| File | Covers |
|---|---|
| `tests/test_keyword_expansion.py` | Feature 2 |
| `tests/test_video_discovery.py` | Feature 1 |
| `tests/test_video_analysis.py` | Features 3, 8 |
| `tests/test_channel_health.py` | Features 4, 5 (includes the spec's 45k-sub/200-view example) |
| `tests/test_topic_classification.py` | Features 6, 7, 11 |
| `tests/test_creator_authority.py` | Feature 9 |
| `tests/test_lead_scoring_v2.py` | Features 10, 11, 12, 5 |
| `tests/test_creator_pipeline_v2.py` | End-to-end pipeline stage ordering (Feature 12) |
| `tests/test_v2_backward_compatibility.py` | Every V1-must-not-change guarantee in §1 |
| `tests/test_v2_migration.py` | Migration/model drift, constraint naming, additive-only guard |

`python -m ruff check .` and `python -m mypy <file>` pass on every new/modified file (mypy strict
findings that pre-exist in V1 files — e.g. `services/youtube_discovery.py`,
`services/creator_pipeline.py`, `utils/logging.py` — are untouched, per "do not rewrite working
code").

---

## 11. Future Version 3 recommendations

1. **Replace the lexicon topic classifier with an embedding-based one.** The current
   `TopicClassificationService` is deterministic and needs no model, which is exactly right for a
   V2 shipped fast — but it cannot generalize past the curated taxonomy. A V3 could embed video
   titles/descriptions and match against topic centroids (or a small classifier), falling back to
   the lexicon approach when the embedding call fails, preserving the "never fails a discovery run"
   guarantee.
2. **Persist per-channel scoring history.** `health_score`/`authority_score`/`lead_score` currently
   overwrite on every re-discovery (`CreatorRepository.upsert`). A `creator_score_history` table
   (channel_id, scored_at, each score) would let V3 show trend lines and catch channels whose
   health is declining over time, not just at the last scrape.
3. **Make the quick screen adaptive.** `QuickScreenService`'s thresholds are static. V3 could learn
   them from the acceptance/rejection ratio of recent runs (e.g. if 95% of channels clearing the
   quick screen are then rejected by quality filters, tighten it) — still capped by an operator-set
   ceiling so it can never over-reject.
4. **Expose the desired-topic taxonomy for user-defined topics at request time**, rather than only
   via the static `config/discovery/topics.json` file — e.g. `POST /discovery/topics` to add one at
   runtime, backed by the same JSON file so no migration is needed.
5. **Turn on Redis for what it already provisions.** §4.7 of `HANDBOOK.md` notes Redis is
   provisioned but unused; V3's video-first sweeps (hundreds of channel IDs per query) are a good
   fit for a Redis-backed dedup set shared across concurrent runner processes, instead of each
   process holding its own in-memory `exclude` set.
6. **A/B the V1 vs. V2 lead score in production** before fully cutting over `LEAD_SCORE_V2_ENABLED`
   by default — store both (`lead_score` plus a shadow `lead_score_v1_shadow` or similar) for a
   observation window and compare downstream outreach conversion, since `lead_score_version` already
   marks which formula produced a given row.
