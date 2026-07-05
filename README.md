# Influencer Discovery Platform

Phase 1 establishes the production foundation for a modular Influencer Discovery Platform.

## Local setup

1. Copy `.env.example` to `.env`.
2. Start services with Docker Compose.
3. Run migrations with Alembic.

```bash
docker compose up --build
docker compose exec api alembic upgrade head
```
