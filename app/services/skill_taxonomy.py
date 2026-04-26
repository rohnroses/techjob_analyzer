SKILL_CATEGORY_LABELS = {
    "languages": "Языки",
    "frameworks": "Фреймворки",
    "data": "Данные",
    "infrastructure": "Инфраструктура",
    "specializations": "Специализации",
}

SKILL_CATEGORY_MAP = {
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
    "Django": "frameworks",
    "FastAPI": "frameworks",
    "React": "frameworks",
    "Vue": "frameworks",
    "Angular": "frameworks",
    "Node.js": "frameworks",
    "Spring Boot": "frameworks",
    "React Native": "frameworks",
    "Next.js": "frameworks",
    "GraphQL": "frameworks",
    "SQL": "data",
    "PostgreSQL": "data",
    "Redis": "data",
    "Kafka": "data",
    "Data Science": "data",
    "Machine Learning": "data",
    "Data Engineering": "data",
    "BI": "data",
    "Data Analytics": "data",
    "Docker": "infrastructure",
    "Kubernetes": "infrastructure",
    "AWS": "infrastructure",
    "Terraform": "infrastructure",
    "Linux": "infrastructure",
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

CATEGORY_ORDER = ["languages", "frameworks", "data", "infrastructure", "specializations"]


def get_skill_category(skill: str) -> str | None:
    return SKILL_CATEGORY_MAP.get(skill)


def get_category_skills(category: str) -> list[str]:
    return [skill for skill, skill_category in SKILL_CATEGORY_MAP.items() if skill_category == category]
