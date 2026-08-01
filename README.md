# Influencer Discovery Platform

Phase 1 establishes the production foundation for a modular Influencer Discovery Platform.

## Version 2 — discovery quality engine

Version 2 adds video-first discovery, semantic keyword expansion, deep video/health/authority
scoring, topic classification and matching, and a rebalanced lead score -- entirely additive and
off by default (`DISCOVERY_V2_ENABLED=false`). See
[`docs/V2_DISCOVERY_ENGINE_GUIDE.md`](docs/V2_DISCOVERY_ENGINE_GUIDE.md) for the architecture,
schema, configuration reference, scoring formulas and migration guide.

## Local setup

1. Copy `.env.example` to `.env`.
2. Start services with Docker Compose.
3. Run migrations with Alembic.

```bash
docker compose up --build
docker compose exec api alembic upgrade head
```

## Outreach

Subject/body copy lives in `templates/outreach_subject.txt` and
`templates/outreach_body.txt` (placeholders: `{{name}}`, `{{email}}`) --
edit those files to change the message, no code changes needed. Both the
database-backed workflow and CSV test mode below render from the same
templates and send through the same SMTP provider.

Production (reads eligible creators from PostgreSQL, updates `outreach_logs`
and `outreach_status`):

```bash
python -m scripts.run_outreach
```

Dry run (renders and prints what would be sent; sends nothing, changes no
status):

```bash
python -m scripts.run_outreach --dry-run
```

CSV test mode -- sends to a fixed `name,email` list instead of querying the
database. Never reads/writes creators or `outreach_logs`:

```bash
python -m scripts.run_outreach --csv test_data/friends.csv --dry-run
python -m scripts.run_outreach --csv test_data/friends.csv
```
