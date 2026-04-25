# Tech Job Market Analyzer Backend

FastAPI backend для аналитики IT-рынка Казахстана. Сервис собирает вакансии из `hh.kz` и Telegram, хранит их в PostgreSQL, строит агрегаты по навыкам и зарплатам, а также отдаёт AI-ответы поверх собранных данных.

## Стек

- Python 3.12
- FastAPI + Pydantic v2
- SQLAlchemy async + Alembic
- PostgreSQL
- Redis
- Celery
- Groq API
- Telethon

## Структура

```text
diploma/
├── app/
│   ├── core/        # settings, DB, cache, pagination
│   ├── models/      # SQLAlchemy models
│   ├── routers/     # auth, parser, analytics, ai, vacancies
│   ├── schemas/     # Pydantic schemas
│   ├── services/    # analytics, AI, parsers, shared rules
│   ├── deps.py
│   ├── main.py
│   └── tasks.py
├── alembic/         # DB migrations
├── scripts/         # manual scripts
├── tests/           # pytest suite
└── pyproject.toml
```

## Обязательные переменные окружения

Файл `.env` должен лежать в `diploma/`.

Минимальный набор:

```env
POSTGRES_DSN=postgresql+asyncpg://postgres:postgres@localhost:5432/tech_jobs
REDIS_URL=redis://localhost:6379/0
GROQ_API_KEY=...
JWT_SECRET=...
```

Дополнительно поддерживаются:

```env
CORS_ORIGINS=http://localhost:3000,https://stack.kz
JWT_COOKIE_NAME=access_token
JWT_COOKIE_SECURE=false
JWT_COOKIE_SAMESITE=lax
CURRENCY_USD_TO_KZT=450
CURRENCY_RUB_TO_KZT=2.2
TELEGRAM_CHANNELS=@workitkz,@devkz_jobs
TELEGRAM_API_ID=...
TELEGRAM_API_HASH=...
TELEGRAM_SESSION_PATH=/app/data/tg_session
```

## Локальный запуск без Docker

```bash
cd diploma
uv sync
uv run uvicorn app.main:app --reload
```

Отдельно:

```bash
cd diploma
uv run celery -A app.tasks worker --loglevel=info
```

## Запуск через Docker

```bash
cd diploma
docker compose up --build
docker compose logs -f app
docker compose exec app alembic upgrade head
docker compose down
```

## Полезные команды

```bash
cd diploma
uv run pytest
uv run python scripts/seed_data.py
docker compose exec app alembic revision --autogenerate -m "describe_change"
```

## API

После запуска документация доступна по `/docs`.

Основные группы маршрутов:

- `/auth` — регистрация, login, logout, текущий пользователь
- `/parser` — запуск парсеров и статусы прогонов
- `/analytics` — агрегаты по навыкам, зарплатам, регионам, трендам
- `/vacancies` — каталог вакансий с фильтрами и пагинацией
- `/ai` — SSE-чат поверх аналитики
- `/health` — readiness endpoint с `200` или `503`

## Тесты и верификация

```bash
cd diploma
uv run pytest
```

Если меняется контракт API, нужно дополнительно проверить:

- cookie-based auth flow
- `/parser/runs/{id}/stream`
- фронтовый клиент в `frontend/lib/api.ts`
