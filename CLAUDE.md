# CLAUDE.md

## Project

**IT Labor Market Analyzer for Kazakhstan** — monolithic FastAPI app that scrapes IT vacancies from hh.kz (HTML scraper) and Telegram channels, stores them in PostgreSQL, and serves aggregated analytics + AI-powered insights via Groq LLaMA.

##

## Architecture

Single service on port **8000**, backed by PostgreSQL and Redis. Celery workers handle async parsing.

```
FastAPI app (port 8000)
  ├── routers/        auth, vacancies, analytics, ai, parser
  ├── services/       hh.py, tg_parser.py, analytics.py, ai.py
  ├── models/         User, Vacancy, ParseRun (SQLAlchemy ORM)
  └── core/           config, db, cache, pagination

Celery worker  — runs HH + Telegram parse tasks
Celery beat    — schedules: HH daily, TG twice daily, cleanup at 1am (Asia/Almaty)
PostgreSQL     — main store, Alembic migrations in alembic/
Redis          — Celery broker/backend + analytics cache (10 min TTL) + rate limiting
```

## Tech Stack

- Python 3.12, `uv` (not pip/poetry)
- FastAPI, async SQLAlchemy, Alembic
- Redis + Celery
- Groq API (LLaMA models): `llama-3.1-8b-instant` for chat, `llama-3.3-70b-versatile` for TG parsing
- Docker Compose

## Key Commands

```bash
docker compose up --build
docker compose exec app alembic upgrade head
docker compose exec app alembic revision --autogenerate -m "description"
uv add <package> && uv sync
python scripts/init_tg_session.py                     # one-time interactive TG auth
```

## Environment

See `.env.example`. Required variables:

```
POSTGRES_DSN=postgresql+asyncpg://...
REDIS_URL=redis://redis:6379/0
GROQ_API_KEY=gsk_...
JWT_SECRET=<random secret>
```

Production must set `JWT_COOKIE_SECURE=True`.

## Module Layout

```
app/
  main.py           FastAPI app + lifespan + CORS
  deps.py           get_current_user, get_admin_user dependencies
  security.py       bcrypt, JWT, cookie helpers
  tasks.py          Celery app + beat schedule + parse tasks
  core/
    config.py       pydantic-settings (Settings)
    db.py           async engine, session factory
    cache.py        Redis helpers + is_rate_limited
    pagination.py   PageParams + Page[T]
  models/           User, Vacancy, ParseRun + mixins (UUID, timestamps, soft-delete)
  routers/          auth, vacancies, analytics, parser, ai
  schemas/          Pydantic request/response models
  services/
    hh.py           HTML scraper for almaty.hh.kz
    tg_parser.py    Telethon + Groq-powered Telegram scraper
    tg_parser_utils.py  Fallback regex extractor, shared helpers
    analytics.py    SQL analytics queries (Redis-cached)
    ai.py           Groq streaming chat + NLP intent detection (1500+ lines)
    ai_prompts.py   System prompt for Groq
    vacancy_rules.py  SKILL_PATTERNS, is_relevant_vacancy filter
    skill_taxonomy.py  46-skill category map
    value_labels.py   Experience/employment label helpers

alembic/            Migrations (001 → 006): vacancies, users, parse_runs, indexes
scripts/
  init_tg_session.py  Interactive Telethon session bootstrap
```

## Working Style

- **Do everything yourself.** Run migrations, builds, checks — never leave manual steps for the user. The user only reviews the result.
- After any DB schema change: immediately run `docker compose exec app alembic upgrade head`.
- After code changes: run type checks / linters / tests as applicable.

## Notes

- `hh.py` scrapes HTML (not the official HH API) — extracts JSON from `<template id="HH-Lux-InitialState">`. Fragile to site changes.
- TG parser requires a pre-initialized Telethon session (`/app/data/tg_session`). Run `init_tg_session.py` once before first deploy.
- AI endpoint (`POST /ai/chat`) is rate-limited: 10 requests/minute per user via Redis counter.
- Analytics queries use raw `text()` SQL with parameterized filters — all user inputs are bound parameters.
