"""
Запускать локально (не в Docker):
  pip install httpx asyncpg sqlalchemy[asyncio] python-dotenv
  python scripts/parse_local.py

Читает POSTGRES_DSN из .env, пишет данные напрямую в БД.
"""
import asyncio
import os
import sys
import uuid
from datetime import datetime

import httpx
from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

DSN = os.environ["POSTGRES_DSN"]

TECH_SEARCH_QUERIES = [
    "Python", "JavaScript", "TypeScript", "Java", "Go",
    "Kotlin", "Swift", "C++", "C#", "PHP", "React", "Vue", "Angular",
    "Node.js", "Django", "FastAPI", "DevOps", "Docker", "Kubernetes",
    "Data Science", "Machine Learning", "QA", "Android", "iOS", "1C",
]

HEADERS = {
    "User-Agent": "TechJobAnalyzerKZ/1.0 (diploma; kaharaha90@gmail.com)",
    "HH-User-Agent": "TechJobAnalyzerKZ/1.0 (diploma; kaharaha90@gmail.com)",
}


async def fetch_page(client: httpx.AsyncClient, query: str, page: int) -> dict:
    r = await client.get(
        "https://api.hh.ru/vacancies",
        params={"text": query, "area": 160, "per_page": 100, "page": page, "only_with_salary": False},
    )
    r.raise_for_status()
    return r.json()


async def fetch_detail(client: httpx.AsyncClient, vid: str) -> dict | None:
    try:
        r = await client.get(f"https://api.hh.ru/vacancies/{vid}")
        r.raise_for_status()
        return r.json()
    except Exception:
        return None


def parse_vacancy(raw: dict, detail: dict | None) -> dict:
    salary = raw.get("salary") or {}
    published_at = None
    if raw.get("published_at"):
        try:
            published_at = datetime.fromisoformat(raw["published_at"])
        except ValueError:
            pass
    skills = [s["name"] for s in (detail or {}).get("key_skills") or []] if detail else []
    return {
        "id": str(uuid.uuid4()),
        "hh_id": str(raw["id"]),
        "title": raw.get("name", ""),
        "company": (raw.get("employer") or {}).get("name"),
        "salary_from": salary.get("from"),
        "salary_to": salary.get("to"),
        "currency": salary.get("currency"),
        "area_name": (raw.get("area") or {}).get("name"),
        "skills": skills,
        "description": detail.get("description") if detail else None,
        "experience": (raw.get("experience") or {}).get("name"),
        "employment": (raw.get("employment") or {}).get("name"),
        "published_at": published_at,
    }


async def main():
    engine = create_async_engine(DSN)
    Session = async_sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    seen: set[str] = set()
    rows: list[dict] = []

    async with httpx.AsyncClient(headers=HEADERS, timeout=30) as client:
        for query in TECH_SEARCH_QUERIES:
            print(f"  {query}...", end=" ", flush=True)
            page = 0
            query_count = 0
            while True:
                try:
                    data = await fetch_page(client, query, page)
                except Exception as e:
                    print(f"ERR({e})")
                    break

                items = [v for v in data.get("items", []) if str(v["id"]) not in seen]
                if not items:
                    break

                for v in items:
                    seen.add(str(v["id"]))
                    await asyncio.sleep(0.15)
                    detail = await fetch_detail(client, str(v["id"]))
                    rows.append(parse_vacancy(v, detail))
                    query_count += 1

                if page >= min(data.get("pages", 1) - 1, 9):
                    break
                page += 1
                await asyncio.sleep(0.3)

            print(f"{query_count} вакансий")

    print(f"\nВсего собрано: {len(rows)}. Сохраняю в БД...")

    async with Session() as db:
        if rows:
            await db.execute(text("""
                INSERT INTO vacancies (id, hh_id, title, company, salary_from, salary_to,
                    currency, area_name, skills, description, experience, employment, published_at)
                VALUES (:id, :hh_id, :title, :company, :salary_from, :salary_to,
                    :currency, :area_name, :skills, :description, :experience, :employment, :published_at)
                ON CONFLICT (hh_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    salary_from = EXCLUDED.salary_from,
                    salary_to = EXCLUDED.salary_to,
                    skills = EXCLUDED.skills,
                    published_at = EXCLUDED.published_at
            """), rows)
            await db.commit()

    print("Готово!")
    await engine.dispose()


asyncio.run(main())
