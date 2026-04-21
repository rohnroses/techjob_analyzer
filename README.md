# Tech Job Market Analyzer — Kazakhstan

Веб-приложение для анализа IT-рынка труда Казахстана. Парсит вакансии с hh.kz, строит аналитику по навыкам и зарплатам, отвечает на вопросы через AI.

## Стек

- **Backend**: FastAPI, SQLAlchemy (async), Alembic, Celery + Redis
- **Frontend**: Next.js 14, TypeScript, Tailwind CSS, Recharts
- **БД**: PostgreSQL 16
- **AI**: Groq API (LLaMA)
- **Инфра**: Docker Compose

## Быстрый старт

### 1. Клонировать репозиторий

```bash
git clone https://github.com/rohnroses/techjob_analyzer.git
cd techjob_analyzer
```

### 2. Создать `.env`

Получи `.env` файл от автора и положи в корень проекта.  
Либо скопируй пример и заполни вручную:

```bash
cp .env.example .env
```

Обязательно заполнить:
- `GROQ_API_KEY` — получить на [console.groq.com](https://console.groq.com)
- `JWT_SECRET` — любая случайная строка (например `openssl rand -hex 32`)

### 3. Запустить

```bash
docker compose up --build
```

Первый запуск скачает образы и применит миграции БД автоматически.

| Сервис | URL |
|---|---|
| API (FastAPI) | http://localhost:8000 |
| API docs | http://localhost:8000/docs |
| Frontend | http://localhost:3000 |

### 4. Запустить фронтенд отдельно (для разработки)

```bash
cd frontend
npm install
npm run dev
```

## Структура проекта

```
├── app/
│   ├── main.py           # FastAPI приложение
│   ├── models/           # SQLAlchemy модели
│   ├── schemas/          # Pydantic схемы
│   ├── routers/          # Эндпоинты (auth, parser, analytics, ai)
│   ├── services/         # Бизнес-логика
│   └── core/             # БД, кэш, конфиг
├── alembic/              # Миграции БД
├── frontend/             # Next.js приложение
├── headhunter_kz_parser/ # Standalone-скрипт для ручного парсинга
├── scripts/              # Вспомогательные скрипты
├── docker-compose.yml
└── .env.example
```

## Основные команды

```bash
# Перезапустить только backend
docker compose up app --build

# Посмотреть логи
docker compose logs -f app

# Применить миграции вручную
docker compose exec app alembic upgrade head

# Создать новую миграцию
docker compose exec app alembic revision --autogenerate -m "description"

# Остановить всё
docker compose down

# Остановить и удалить данные БД
docker compose down -v
```

## API

После запуска интерактивная документация доступна на http://localhost:8000/docs

Основные группы эндпоинтов:
- `/auth` — регистрация и вход (JWT)
- `/parser` — запуск парсинга hh.kz
- `/analytics` — аналитика по навыкам и зарплатам
- `/ai` — вопросы к AI по рынку труда
