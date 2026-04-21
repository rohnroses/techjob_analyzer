"""
Seed script — inserts realistic IT vacancy data for Kazakhstan.
Run: docker compose exec app python scripts/seed_data.py
"""
import asyncio
import random
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import insert, text

import sys
sys.path.insert(0, "/app")

from app.core.db import SessionLocal
from app.models.vacancy import Vacancy

COMPANIES = [
    "Kaspi.kz", "Kolesa Group", "Jusan Bank", "Halyk Bank", "BTS Digital",
    "Beeline Kazakhstan", "Kcell", "Chocofamily", "Technodom", "Sulpak",
    "ioka", "Forte Bank", "Freedom Finance", "DAR", "EPAM Kazakhstan",
]

CITIES = ["Алматы", "Астана", "Шымкент", "Актобе", "Алматы", "Алматы", "Астана"]
EXPERIENCES = ["Нет опыта", "От 1 года до 3 лет", "От 3 до 6 лет", "Более 6 лет"]
EMPLOYMENTS = ["Полная занятость", "Удалённая работа", "Гибридный график"]

VACANCIES = [
    {"title": "Python Backend Developer", "skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Redis", "SQLAlchemy"], "salary_range": (350_000, 800_000), "exp_weight": [0.1, 0.4, 0.35, 0.15]},
    {"title": "Python Developer", "skills": ["Python", "Django", "REST API", "PostgreSQL", "Git"], "salary_range": (300_000, 700_000), "exp_weight": [0.15, 0.45, 0.3, 0.1]},
    {"title": "Frontend Developer (React)", "skills": ["React", "TypeScript", "JavaScript", "CSS", "Redux"], "salary_range": (300_000, 700_000), "exp_weight": [0.1, 0.45, 0.35, 0.1]},
    {"title": "Full Stack Developer", "skills": ["React", "Node.js", "TypeScript", "PostgreSQL", "Docker"], "salary_range": (400_000, 900_000), "exp_weight": [0.05, 0.35, 0.4, 0.2]},
    {"title": "Java Backend Developer", "skills": ["Java", "Spring Boot", "PostgreSQL", "Kafka", "Docker", "Kubernetes"], "salary_range": (400_000, 950_000), "exp_weight": [0.05, 0.3, 0.45, 0.2]},
    {"title": "Android Developer", "skills": ["Kotlin", "Android SDK", "MVVM", "Retrofit", "Coroutines"], "salary_range": (350_000, 800_000), "exp_weight": [0.1, 0.4, 0.35, 0.15]},
    {"title": "iOS Developer", "skills": ["Swift", "iOS SDK", "SwiftUI", "UIKit", "CoreData"], "salary_range": (350_000, 850_000), "exp_weight": [0.1, 0.35, 0.4, 0.15]},
    {"title": "DevOps Engineer", "skills": ["Docker", "Kubernetes", "CI/CD", "AWS", "Terraform", "Linux"], "salary_range": (450_000, 1_100_000), "exp_weight": [0.05, 0.25, 0.45, 0.25]},
    {"title": "Data Scientist", "skills": ["Python", "Machine Learning", "TensorFlow", "Pandas", "SQL"], "salary_range": (400_000, 950_000), "exp_weight": [0.05, 0.3, 0.45, 0.2]},
    {"title": "QA Engineer", "skills": ["Selenium", "Python", "Postman", "SQL", "JIRA"], "salary_range": (200_000, 500_000), "exp_weight": [0.2, 0.5, 0.25, 0.05]},
    {"title": "1С Разработчик", "skills": ["1С", "SQL", "Bitrix"], "salary_range": (250_000, 600_000), "exp_weight": [0.1, 0.4, 0.35, 0.15]},
    {"title": "Go Developer", "skills": ["Go", "gRPC", "PostgreSQL", "Redis", "Docker", "Kubernetes"], "salary_range": (450_000, 1_000_000), "exp_weight": [0.05, 0.3, 0.45, 0.2]},
    {"title": "Node.js Developer", "skills": ["Node.js", "JavaScript", "TypeScript", "Express", "PostgreSQL"], "salary_range": (300_000, 700_000), "exp_weight": [0.1, 0.4, 0.35, 0.15]},
    {"title": "Vue.js Frontend Developer", "skills": ["Vue.js", "JavaScript", "TypeScript", "CSS", "Vuex"], "salary_range": (280_000, 650_000), "exp_weight": [0.15, 0.45, 0.3, 0.1]},
    {"title": "Data Engineer", "skills": ["Python", "Apache Spark", "Kafka", "SQL", "Airflow", "AWS"], "salary_range": (450_000, 1_000_000), "exp_weight": [0.05, 0.25, 0.45, 0.25]},
    {"title": "ML Engineer", "skills": ["Python", "Machine Learning", "PyTorch", "MLflow", "Docker"], "salary_range": (500_000, 1_200_000), "exp_weight": [0.05, 0.25, 0.45, 0.25]},
    {"title": "C# .NET Developer", "skills": ["C#", ".NET", "ASP.NET Core", "SQL Server", "Entity Framework"], "salary_range": (350_000, 800_000), "exp_weight": [0.1, 0.4, 0.35, 0.15]},
    {"title": "Системный аналитик", "skills": ["SQL", "BPMN", "UML", "JIRA", "REST API"], "salary_range": (250_000, 600_000), "exp_weight": [0.1, 0.4, 0.35, 0.15]},
    {"title": "Технический директор / CTO", "skills": ["Python", "Java", "Docker", "Kubernetes", "AWS"], "salary_range": (1_000_000, 2_500_000), "exp_weight": [0.0, 0.0, 0.2, 0.8]},
    {"title": "Менеджер IT-проектов", "skills": ["JIRA", "Agile", "Scrum", "Confluence"], "salary_range": (350_000, 800_000), "exp_weight": [0.0, 0.2, 0.5, 0.3]},
]

COUNTS_PER_TYPE = 60


def random_salary(low, high):
    if random.random() < 0.15:
        return None, None
    sal_from = random.randint(low, (low + high) // 2)
    sal_to = random.randint(sal_from, high)
    if random.random() < 0.3:
        return sal_from, None
    return sal_from, sal_to


async def seed():
    async with SessionLocal() as db:
        await db.execute(text("TRUNCATE vacancies RESTART IDENTITY CASCADE"))
        await db.commit()

        rows = []
        now = datetime.now(timezone.utc)

        for template in VACANCIES:
            for _ in range(COUNTS_PER_TYPE):
                exp = random.choices(EXPERIENCES, weights=template["exp_weight"])[0]
                sal_from, sal_to = random_salary(*template["salary_range"])
                num_skills = random.randint(3, len(template["skills"]))
                skills = random.sample(template["skills"], num_skills)

                rows.append({
                    "id": uuid.uuid4(),
                    "hh_id": str(uuid.uuid4().int)[:10],
                    "title": template["title"],
                    "company": random.choice(COMPANIES),
                    "salary_from": sal_from,
                    "salary_to": sal_to,
                    "currency": "KZT" if sal_from else None,
                    "area_name": random.choice(CITIES),
                    "skills": skills,
                    "description": None,
                    "experience": exp,
                    "employment": random.choice(EMPLOYMENTS),
                    "published_at": now - timedelta(days=random.randint(0, 180)),
                })

        await db.execute(insert(Vacancy), rows)
        await db.commit()
        print(f"Inserted {len(rows)} vacancies.")


asyncio.run(seed())
