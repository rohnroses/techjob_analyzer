# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

**IT Labor Market Analyzer for Kazakhstan** — a microservices web app that scrapes IT vacancies from hh.kz, aggregates analytics, and provides AI-powered insights via RAG.

## Architecture

Four services communicating through Docker Compose (internal network `diploma_net`):

| Service | Port | Role |
|---|---|---|
| `api-gateway` | 8000 | JWT auth, reverse proxy to internal services |
| `parser-service` | 8001 | Scrapes hh.kz API on schedule (APScheduler), writes to PostgreSQL |
| `analytics-service` | 8002 | Aggregates top skills, salary by stack, trends |
| `ai-service` | 8003 | RAG: user question → DB context → Claude API → streaming response |
| `frontend` | 3000 | Next.js dashboard with Recharts visualizations |

All backend services share **one PostgreSQL instance** and one **Redis instance**. Celery workers run inside `parser-service` for async jobs.

## Data Flow

1. `parser-service` → `GET https://api.hh.ru/vacancies?area=160&text=<tech>` (no auth needed, max 2000 results split by tech category) → stores raw vacancies in PostgreSQL.
2. `analytics-service` reads from PostgreSQL and returns aggregated JSON (no writes).
3. `ai-service` builds a prompt from DB context + user question, calls `claude-sonnet-4-6` (or latest), streams the response back through `api-gateway`.
4. `api-gateway` validates JWT on every inbound request, proxies to the appropriate internal service via `httpx`.

## Tech Stack

- **Runtime**: Python 3.12, managed with `uv` (not pip/poetry)
- **Framework**: FastAPI with async SQLAlchemy + Alembic migrations
- **Cache/Queue**: Redis + Celery
- **Frontend**: Next.js 14, TypeScript, Tailwind CSS, Recharts
- **Infra**: Docker Compose

## Key Commands

```bash
# Start all services
docker compose up --build

# Start specific service
docker compose up api-gateway --build

# Run Alembic migration (inside parser-service container)
docker compose exec parser-service alembic upgrade head

# Generate new migration
docker compose exec parser-service alembic revision --autogenerate -m "description"

# Install Python deps (use uv, not pip)
uv add <package>
uv sync

# Run a single pytest test
docker compose exec <service> pytest tests/test_file.py::test_name -v

# Frontend dev
cd frontend && npm run dev
cd frontend && npm run build && npm run start
```

## hh.kz API

- Base URL: `https://api.hh.ru/vacancies`
- Kazakhstan: `area=160`, Almaty: `area=159`
- No authentication required for reads
- 2000-result cap per query → bypass by splitting into multiple queries by tech category (Python, JavaScript, Java, etc.)

## Environment

Copy `.env.example` to `.env`. Key variables:

```
POSTGRES_DSN=postgresql+asyncpg://...
REDIS_URL=redis://redis:6379/0
ANTHROPIC_API_KEY=...
JWT_SECRET=...
HH_API_BASE=https://api.hh.ru
```

## Service Layout Convention

Each FastAPI service follows this structure:
```
<service>/
  app/
    main.py        # FastAPI app + lifespan
    models.py      # SQLAlchemy ORM models
    schemas.py     # Pydantic schemas
    routers/       # APIRouter modules
    services/      # Business logic
    db.py          # Async engine + session factory
  alembic/         # Only in parser-service (source of truth for schema)
  Dockerfile
  pyproject.toml
```

Alembic migrations live **only in `parser-service`**; other services import the same ORM models but do not run migrations.

## Behavioral Guidelines

These guidelines bias toward caution over speed. For trivial tasks, use judgment.

### 1. Think Before Coding

Before implementing: state assumptions explicitly, ask if uncertain. If multiple interpretations exist, present them — don't pick silently. If something is unclear, stop, name what's confusing, and ask.

### 2. Simplicity First

Minimum code that solves the problem. No features beyond what was asked, no abstractions for single-use code, no "flexibility" that wasn't requested, no error handling for impossible scenarios. If 200 lines could be 50, rewrite it.

### 3. Surgical Changes

Touch only what you must. Don't improve adjacent code, comments, or formatting. Match existing style. If unrelated dead code is noticed, mention it — don't delete it. Remove imports/variables/functions that **your** changes made unused; don't remove pre-existing dead code unless asked.

Every changed line should trace directly to the user's request.

### 4. Goal-Driven Execution

Transform tasks into verifiable goals before coding:

- "Fix the bug" → write a test that reproduces it, then make it pass
- "Refactor X" → ensure tests pass before and after

For multi-step tasks, state a brief plan with per-step verification criteria before starting.

## Behavioral Anti-Patterns (with Examples)

### Think Before Coding

**Wrong** — silent assumptions:
```python
# User said "export user data" → LLM assumes file, format, fields, ALL users
def export_users(format='json'):
    users = User.query.all()
    with open('users.json', 'w') as f:
        json.dump([u.to_dict() for u in users], f)
```

**Right** — surface assumptions first:
```
Before implementing, I need to clarify:
1. Scope: all users or filtered? (privacy implications)
2. Format: browser download, background job, or API endpoint?
3. Fields: which ones? (some may be sensitive)

Simplest approach: API endpoint returning paginated JSON. What's your preference?
```

---

### Simplicity First

**Wrong** — over-abstraction for a single use case:
```python
class DiscountStrategy(ABC):
    @abstractmethod
    def calculate(self, amount: float) -> float: ...

class PercentageDiscount(DiscountStrategy): ...
class FixedDiscount(DiscountStrategy): ...
class DiscountCalculator:
    def __init__(self, config: DiscountConfig): ...
```

**Right** — minimum that solves today's problem:
```python
def calculate_discount(amount: float, percent: float) -> float:
    return amount * (percent / 100)
```

Add complexity only when multiple discount types are actually needed.

---

### Surgical Changes

**Wrong** — fix empty email bug + bonus refactoring:
```python
# Changed: quote style, added type hints, docstring, username validation nobody asked for
def validate_user(user_data: dict) -> bool:
    """Validate user data."""
    email = user_data.get('email', '').strip()
    if not email:
        raise ValueError("Email required")
    if '@' not in email or '.' not in email.split('@')[1]:  # "improved" beyond the bug
        raise ValueError("Invalid email")
    username = user_data.get('username', '').strip()
    if not username or len(username) < 3:  # nobody asked
        raise ValueError("Username invalid")
```

**Right** — only the lines that fix the reported bug:
```python
def validate_user(user_data):
    # Check email format
    email = user_data.get('email', '')
    if not email or not email.strip():   # ← fix: was crashing on empty
        raise ValueError("Email required")
    if '@' not in email:
        raise ValueError("Invalid email")
    # Check username
    if not user_data.get('username'):
        raise ValueError("Username required")
    return True
```

Matched: single quotes, no type hints, existing spacing and comment style.

---

### Goal-Driven Execution

**Wrong** — vague plan:
```
I'll fix the authentication system by reviewing the code, identifying issues,
making improvements, and testing the changes.
```

**Right** — verifiable steps:
```
Specific issue: users stay logged in after password change.

Plan:
1. Write test: change password → verify old session invalidated
   Verify: test fails (reproduces bug)
2. Implement: invalidate sessions on password change
   Verify: test passes
3. Check: existing auth tests still pass
   Verify: full suite green
```

**Right** — reproduce before fixing:
```python
# 1. First reproduce
def test_sort_with_duplicate_scores():
    scores = [{'name': 'Alice', 'score': 100}, {'name': 'Bob', 'score': 100}]
    result = sort_scores(scores)
    assert result[0]['name'] == 'Alice'  # fails → bug confirmed

# 2. Then fix
def sort_scores(scores):
    return sorted(scores, key=lambda x: (-x['score'], x['name']))

# 3. Verify test passes
```
