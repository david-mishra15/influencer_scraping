# Creator Quality Scoring Engine — Guide

This guide covers the v2 upgrade: the discovery pipeline now fetches each
channel's recent videos, computes quality metrics, applies configurable
filters, and computes a 0–100 lead score before saving a creator.

## 1. Pipeline overview

```
Keyword
  -> YouTube Search                    (unchanged)
  -> Fetch Channel Details             (channels.list + contentDetails)
  -> Fetch Latest Videos               (playlistItems.list + videos.list)
  -> Compute Quality Metrics           (services/quality_metrics.py)
  -> Apply Quality Filters             (services/lead_scoring.py: QualityFilterService)
  -> Lead Scoring                      (services/lead_scoring.py: LeadScoringService)
  -> Save Qualified Creator            (only if filters pass AND lead_score >= threshold)
  -> Email Extraction                  (unchanged)
```

All of this lives in one place: `services/creator_pipeline.py` ->
`CreatorDiscoveryPipeline`. It is used by all three places that turn a
channel ID into a saved `Creator` row, so behavior is identical everywhere:

| Entry point | File |
|---|---|
| Automated resumable job runner (`scripts/run_discovery.py`) | `services/discovery_runner.py` |
| Direct API endpoint | `api/youtube_routes.py` (`GET /api/v1/youtube/search`) |
| Legacy queue worker (`workers/profile_worker.py`) | `services/profile_processor.py` |

## 2. The 7 quality metrics

Computed per channel from up to `CREATOR_VIDEO_SAMPLE_SIZE` of its most
recent uploads (fetched via its uploads playlist — cheap, no extra YouTube
quota beyond 2 list calls per channel):

| Metric | Column | How it's computed |
|---|---|---|
| Average Views | `avg_views` | Mean view count of the `CREATOR_LATEST_VIDEOS_COUNT` newest videos |
| Engagement Rate | `engagement_rate` | `avg_views / subscriber_count * 100` |
| Recent Activity | `last_upload_date`, `last_upload_days` | Publish date of the newest fetched video, and days since |
| Upload Frequency | `uploads_last_90_days` | Count of fetched videos published within `CREATOR_UPLOAD_FREQUENCY_WINDOW_DAYS` |
| Growth Trend | `growth_trend` | Compares avg views of the newest half vs. older half of the sample: `growing` / `stable` / `declining` / `unknown` (fewer than 4 videos) |
| Video Count | *(reuses existing `video_count`)* | Channel's total upload count — no new column, since one already existed |
| Lead Score | `lead_score` | Weighted 0–100 composite of everything above, see §4 |

## 3. Configuration reference

All settings live in `config/settings.py` and are overridable via env vars
(uppercase of the field name) — see `.env.example`. Every `MIN_*`/`MAX_*`
threshold follows one rule: **a value of `0` (or, for `MAX_LAST_UPLOAD_DAYS`,
`0`) disables that specific filter** without touching code.

### Fetch sizing

| Setting | Default | Meaning |
|---|---|---|
| `CREATOR_LATEST_VIDEOS_COUNT` | `10` | Videos used for `avg_views` / growth-trend comparison |
| `CREATOR_VIDEO_SAMPLE_SIZE` | `50` | Total videos fetched per channel (upload-frequency pool; capped at YouTube's 50/page) |
| `CREATOR_UPLOAD_FREQUENCY_WINDOW_DAYS` | `90` | Window for `uploads_last_90_days` |

### Quality filters (hard reject — channel is never saved)

| Setting | Default | Rejects when |
|---|---|---|
| `CREATOR_MIN_SUBSCRIBERS` / `CREATOR_MAX_SUBSCRIBERS` | `5,000` / `40,000` | Subscriber count outside range (checked early, before fetching videos) |
| `MIN_AVERAGE_VIEWS` | `500` | `avg_views` below this |
| `MIN_ENGAGEMENT_RATE` | `1.0` (%) | `engagement_rate` below this |
| `MAX_LAST_UPLOAD_DAYS` | `90` | No upload within this many days (inactive channel) |
| `MIN_UPLOADS_LAST_90_DAYS` | `1` | Fewer uploads than this in the window |
| `MIN_TOTAL_VIDEO_COUNT` | `5` | Channel's total video count below this |
| `LEAD_SCORE_THRESHOLD` | `40` | Computed `lead_score` below this (checked last, after everything above passes) |

### Growth trend classification

| Setting | Default | Meaning |
|---|---|---|
| `GROWTH_TREND_GROWTH_RATIO` | `1.2` | Recent-half avg views ÷ older-half avg views ≥ this → `growing` |
| `GROWTH_TREND_DECLINE_RATIO` | `0.8` | ≤ this → `declining`; between the two → `stable` |

### Lead score weights (default sum = 100)

| Setting | Default weight |
|---|---|
| `LEAD_SCORE_WEIGHT_SUBSCRIBER_QUALITY` | 15 |
| `LEAD_SCORE_WEIGHT_AVERAGE_VIEWS` | 25 |
| `LEAD_SCORE_WEIGHT_ENGAGEMENT` | 25 |
| `LEAD_SCORE_WEIGHT_RECENT_UPLOAD` | 10 |
| `LEAD_SCORE_WEIGHT_UPLOAD_FREQUENCY` | 10 |
| `LEAD_SCORE_WEIGHT_GROWTH_TREND` | 10 |
| `LEAD_SCORE_WEIGHT_VIDEO_COUNT` | 5 |
| `LEAD_SCORE_TARGET_MULTIPLIER` | `3.0` — a component scores 100 once its value reaches `floor_threshold x this` |
| `LEAD_SCORE_GROWTH_TREND_GROWING_SCORE` | 100 |
| `LEAD_SCORE_GROWTH_TREND_STABLE_SCORE` | 60 |
| `LEAD_SCORE_GROWTH_TREND_DECLINING_SCORE` | 20 |
| `LEAD_SCORE_GROWTH_TREND_UNKNOWN_SCORE` | 50 |

## 4. How the lead score is computed

Each of the 7 components is normalized to 0–100, then combined using the
configured weights:

```
lead_score = round( Σ(component_score_i * weight_i) / Σ(weight_i) )
```

- **Subscriber quality**: linear position of `subscriber_count` within
  `[CREATOR_MIN_SUBSCRIBERS, CREATOR_MAX_SUBSCRIBERS]`.
- **Average views / Engagement / Upload frequency / Video count**: scaled
  to 100 at `threshold x LEAD_SCORE_TARGET_MULTIPLIER` (e.g. with defaults,
  `avg_views` maxes out its component at `500 x 3 = 1,500` views).
- **Recent upload**: `(1 - last_upload_days / MAX_LAST_UPLOAD_DAYS) * 100`.
- **Growth trend**: looked up directly from the
  `LEAD_SCORE_GROWTH_TREND_*_SCORE` settings.

Tune weights/multiplier to change what "quality" means for your use case
without touching code — e.g. to weight engagement much more heavily than
raw reach:

```bash
LEAD_SCORE_WEIGHT_ENGAGEMENT=50
LEAD_SCORE_WEIGHT_AVERAGE_VIEWS=10
```

## 5. Database migration

New Alembic revision `202607040008_add_creator_quality_scoring.py` adds the
7 columns (`avg_views`, `engagement_rate`, `last_upload_date`,
`last_upload_days`, `uploads_last_90_days`, `growth_trend`, `lead_score`),
their check constraints, and indexes. Apply it the normal way:

```bash
# with the stack running (docker compose up -d)
docker compose exec api alembic upgrade head

# or locally against a configured DATABASE_URL
alembic upgrade head
```

Rollback: `alembic downgrade -1` reverses all 7 columns, their constraints,
indexes, and drops the `growth_trend` enum type.

No existing columns were touched, and every new column is nullable or has a
safe default (`uploads_last_90_days`/`lead_score` default to `0`) — existing
rows load fine with no backfill required.

## 6. API changes

`GET /api/v1/influencers`, `GET /api/v1/creators/search`, and
`GET|POST /api/v1/export/csv` all gained 6 new optional query params:

| Param | Type | Example |
|---|---|---|
| `min_lead_score` | int 0–100 | `?min_lead_score=60` |
| `min_engagement_rate` | float | `?min_engagement_rate=2.5` |
| `min_avg_views` | int | `?min_avg_views=5000` |
| `growth_trend` | `growing`\|`stable`\|`declining`\|`unknown` | `?growth_trend=growing` |
| `max_last_upload_days` | int | `?max_last_upload_days=30` (only active channels) |
| `min_uploads_last_90_days` | int | `?min_uploads_last_90_days=4` |

Example — top-scoring, actively growing creators active in the last month:

```
GET /api/v1/creators/search?growth_trend=growing&min_lead_score=70&max_last_upload_days=30
```

Results are now ordered by `lead_score DESC` first, then subscriber count.

`GET /api/v1/youtube/search` (the live-discovery endpoint) now runs the
full pipeline and returns the 7 new metric fields alongside the existing
channel fields for every saved creator.

Full interactive docs: `GET /docs` (Swagger UI) — all new params/fields are
auto-documented from the FastAPI/Pydantic schemas.

## 7. CSV export changes

Both `/api/v1/export/csv` and `scripts/export_creators.py` now include 6
new trailing columns: **Lead Score, Engagement Rate, Average Views, Growth
Trend, Recent Upload, Upload Frequency**. Existing columns/order are
unchanged (additive only).

## 8. Testing

```bash
pytest                                  # full suite
pytest tests/test_quality_metrics.py    # metric math (avg views, engagement, growth trend, ...)
pytest tests/test_lead_scoring.py       # filter thresholds + score weighting
pytest tests/test_creator_pipeline.py   # end-to-end pipeline behavior
```

## 9. Common tuning recipes

**Disable a filter entirely** (e.g. don't reject on upload frequency):
```bash
MIN_UPLOADS_LAST_90_DAYS=0
```

**Loosen everything back to pre-upgrade behavior** (subscriber range only):
```bash
MIN_AVERAGE_VIEWS=0
MIN_ENGAGEMENT_RATE=0
MAX_LAST_UPLOAD_DAYS=0
MIN_UPLOADS_LAST_90_DAYS=0
MIN_TOTAL_VIDEO_COUNT=0
LEAD_SCORE_THRESHOLD=0
```

**Make scoring stricter** (only very strong leads pass):
```bash
LEAD_SCORE_THRESHOLD=70
MIN_ENGAGEMENT_RATE=3.0
```

**Widen the video sample for very active channels** (uploads_last_90_days
undercounts if a channel posts more than `CREATOR_VIDEO_SAMPLE_SIZE` times
in the window — max useful value is 50, YouTube's page-size limit):
```bash
CREATOR_VIDEO_SAMPLE_SIZE=50
```
