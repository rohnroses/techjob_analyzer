from groq import AsyncGroq

from app.core.config import settings

client = AsyncGroq(api_key=settings.GROQ_API_KEY)

SKILL_FETCH_LIMIT = 200
SKILL_FETCH_LIMIT_LARGE = 300
SALARY_TOP_LIMIT = 15
SALARY_THRESHOLD_KZT = 800_000
SHORT_LIST_LIMIT = 6

CATEGORY_HINTS = {
    "languages": ["язык", "языки", "language", "languages"],
    "backend_frameworks": ["бэкенд фреймворк", "backend framework", "backend frameworks", "серверный фреймворк", "fastapi", "django", "spring boot", "node.js", "graphql"],
    "frontend_frameworks": ["фронтенд фреймворк", "frontend framework", "frontend frameworks", "react", "vue", "angular", "next.js", "react native"],
    "data": ["data", "данн", "ml", "machine learning", "analytics", "bi", "sql", "postgres", "redis", "kafka"],
    "infrastructure": ["infra", "инфра", "devops tools", "docker", "kubernetes", "aws", "terraform", "linux"],
    "specializations": ["роль", "roles", "specialization", "specializations", "backend", "frontend", "fullstack", "qa", "devops", "android", "ios"],
}

TRACKED_SKILLS = [
    "Python", "JavaScript", "TypeScript", "Java", "Go", "Kotlin", "Swift", "C++", "C#",
    "PHP", "1C", "Django", "FastAPI", "React", "Vue", "Angular", "Node.js", "Next.js",
    "Spring Boot", "React Native", "SQL", "PostgreSQL", "Redis", "Kafka", "Data Science",
    "Machine Learning", "Data Engineering", "Data Analytics", "Docker", "Kubernetes", "AWS",
    "Terraform", "Linux", "Backend", "Frontend", "Fullstack", "QA", "DevOps", "Android", "iOS",
]

EXPERIENCE_KEYWORDS = {
    "noExperience": ["без опыта", "intern", "internship", "стажер", "стажёр", "junior"],
    "between1And3": ["1-3", "1–3", "middle", "мидл", "middle+"],
    "between3And6": ["3-6", "3–6", "senior", "сеньор", "lead", "тимлид", "team lead"],
    "moreThan6": ["6+", "6 +", "более 6", "more than 6", "principal", "staff"],
}

EMPLOYMENT_KEYWORDS = {
    "FULL": ["полная", "full time", "full-time", "fulltime"],
    "PART": ["частичная", "part time", "part-time", "parttime"],
    "PROJECT": ["проект", "project"],
    "FLY_IN_FLY_OUT": ["вахта", "fly in fly out", "fly-in-fly-out"],
    "SIDE_JOB": ["подработка", "side job", "side-job"],
}

REGION_ALIASES = {
    "Алматы": ["алматы", "алмате", "алмату", "алматой"],
    "Астана": ["астана", "астане", "астану", "астаной", "астаны"],
    "Шымкент": ["шымкент", "шымкенте", "шымкента"],
    "Караганда": ["караганда", "караганде", "караганду", "караганды"],
    "Костанай": ["костанай", "костанае", "костаная"],
    "Павлодар": ["павлодар", "павлодаре", "павлодара"],
    "Атырау": ["атырау", "атыраў", "атырауе"],
    "Актау": ["актау", "актауе", "актауға"],
    "Актобе": ["актобе", "актобе́", "актобе", "актобе́де"],
    "Усть-Каменогорск": ["усть-каменогорск", "усть-каменогорске", "усть каменогорск"],
    "Петропавловск": ["петропавловск", "петропавловске", "петропавловска"],
    "Семей": ["семей", "семее", "семеее", "семее", "семеее"],
}
