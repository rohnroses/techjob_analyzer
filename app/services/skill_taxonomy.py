SKILL_CATEGORY_LABELS = {
    "languages": "Языки",
    "backend_frameworks": "Бэкенд-фреймворки",
    "frontend_frameworks": "Фронтенд-фреймворки",
    "data": "Данные",
    "infrastructure": "Инфраструктура",
    "specializations": "Специализации",
}

SKILL_CATEGORY_MAP = {
    # Languages
    "Python": "languages",
    "JavaScript": "languages",
    "TypeScript": "languages",
    "Java": "languages",
    "Go": "languages",
    "Kotlin": "languages",
    "Swift": "languages",
    "C++": "languages",
    "C#": "languages",
    "PHP": "languages",
    "Ruby": "languages",
    "Rust": "languages",
    "1C": "languages",
    # Backend frameworks & runtimes
    "Django": "backend_frameworks",
    "FastAPI": "backend_frameworks",
    "Spring Boot": "backend_frameworks",
    "Node.js": "backend_frameworks",
    "GraphQL": "backend_frameworks",
    # Frontend frameworks & libraries
    "React": "frontend_frameworks",
    "Vue": "frontend_frameworks",
    "Angular": "frontend_frameworks",
    "React Native": "frontend_frameworks",
    "Next.js": "frontend_frameworks",
    # Data
    "SQL": "data",
    "PostgreSQL": "data",
    "Redis": "data",
    "Kafka": "data",
    "Data Science": "data",
    "Machine Learning": "data",
    "Data Engineering": "data",
    "BI": "data",
    "Data Analytics": "data",
    # Infrastructure
    "Docker": "infrastructure",
    "Kubernetes": "infrastructure",
    "AWS": "infrastructure",
    "Terraform": "infrastructure",
    "Linux": "infrastructure",
    # Specializations / roles
    "Backend": "specializations",
    "Frontend": "specializations",
    "fullstack": "specializations",
    "QA": "specializations",
    "DevOps": "specializations",
    "Android": "specializations",
    "iOS": "specializations",
    "SAP": "specializations",
    "Bitrix": "specializations",
    "Security": "specializations",
    "System Administration": "specializations",
    "System Analysis": "specializations",
    "Business Analysis": "specializations",
    "Unity": "specializations",
}

CATEGORY_ORDER = [
    "languages",
    "backend_frameworks",
    "frontend_frameworks",
    "data",
    "infrastructure",
    "specializations",
]


def get_skill_category(skill: str) -> str | None:
    return SKILL_CATEGORY_MAP.get(skill)


def get_category_skills(category: str) -> list[str]:
    return [skill for skill, cat in SKILL_CATEGORY_MAP.items() if cat == category]
