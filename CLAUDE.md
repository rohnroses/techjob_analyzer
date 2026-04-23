# CLAUDE.md

## Project

**IT Labor Market Analyzer for Kazakhstan** — microservices app that scrapes IT vacancies from hh.kz, aggregates analytics, and provides AI-powered insights via RAG.

## Architecture

| Service | Port | Role |
|---|---|---|
| `api-gateway` | 8000 | JWT auth, reverse proxy |
| `parser-service` | 8001 | Scrapes hh.kz, writes to PostgreSQL |
| `analytics-service` | 8002 | Aggregates skills, salary, trends |
| `ai-service` | 8003 | RAG → Claude API → streaming response |
| `frontend` | 3000 | Next.js + Recharts |

All services share one PostgreSQL + one Redis. Celery workers in `parser-service`.

## Tech Stack

- Python 3.12, `uv` (not pip/poetry)
- FastAPI, async SQLAlchemy, Alembic
- Redis + Celery
- Next.js 14, TypeScript, Tailwind, Recharts
- Docker Compose (`diploma_net`)

## Key Commands

```bash
docker compose up --build
docker compose exec parser-service alembic upgrade head
docker compose exec parser-service alembic revision --autogenerate -m "description"
uv add <package> && uv sync
```

## hh.kz API

- `https://api.hh.ru/vacancies` — no auth needed
- Kazakhstan: `area=160`, Almaty: `area=159`
- 2000-result cap → split by tech category

## Environment

```
POSTGRES_DSN=postgresql+asyncpg://...
REDIS_URL=redis://redis:6379/0
ANTHROPIC_API_KEY=...
JWT_SECRET=...
HH_API_BASE=https://api.hh.ru
```

## Service Layout

```
<service>/app/
  main.py       # FastAPI app + lifespan
  models.py     # SQLAlchemy ORM
  schemas.py    # Pydantic
  routers/
  services/
  db.py
```

Alembic migrations live **only in `parser-service`**.
