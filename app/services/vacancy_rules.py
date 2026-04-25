import re

from app.services.skill_taxonomy import SKILL_CATEGORY_MAP

SKILL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Python", re.compile(r"\bpython\b", re.I)),
    ("JavaScript", re.compile(r"\bjavascript\b", re.I)),
    ("TypeScript", re.compile(r"\btypescript\b", re.I)),
    ("Java", re.compile(r"(?<!script)\bjava\b", re.I)),
    ("Go", re.compile(r"\bgolang\b|\bgo\s+developer\b|\bgo\s+engineer\b|\bgo\s+разработчик\b|язык\s+go\b|\bна\s+go\b|\bbackend\s+go\b|\bgo\s+backend\b", re.I)),
    ("Kotlin", re.compile(r"\bkotlin\b", re.I)),
    ("Swift", re.compile(r"\bswift\b", re.I)),
    ("C++", re.compile(r"\bc\+\+\b", re.I)),
    ("C#", re.compile(r"(?:[cс]\s*#|\.\s*net|asp\s*\.?\s*net)", re.I)),
    ("PHP", re.compile(r"\bphp\b", re.I)),
    ("Ruby", re.compile(r"\bruby\b", re.I)),
    ("Rust", re.compile(r"\brust\b", re.I)),
    ("React", re.compile(r"\breact\b", re.I)),
    ("Vue", re.compile(r"\bvue(?:\.js)?\b", re.I)),
    ("Angular", re.compile(r"\bangular\b", re.I)),
    ("Node.js", re.compile(r"\bnode(?:\.js)?\b", re.I)),
    ("Django", re.compile(r"\bdjango\b", re.I)),
    ("FastAPI", re.compile(r"\bfastapi\b", re.I)),
    ("DevOps", re.compile(r"\bdevops\b|\bdevsecops\b|\bsre\b", re.I)),
    ("Docker", re.compile(r"\bdocker\b", re.I)),
    ("Kubernetes", re.compile(r"\bkubernetes\b|\bk8s\b", re.I)),
    ("AWS", re.compile(r"\baws\b|amazon web services", re.I)),
    ("Data Science", re.compile(r"\bdata science\b|data scientist|аналитик данных|data analyst", re.I)),
    ("Machine Learning", re.compile(r"\bmachine learning\b|\bml\b|ml engineer|llm|ai engineer|\bartificial intelligence\b", re.I)),
    ("Data Engineering", re.compile(r"\bdata engineer(?:ing)?\b|дата-инженер|инженер данных", re.I)),
    ("BI", re.compile(r"\bbi\b|business intelligence|bi-аналитик|power bi|tableau", re.I)),
    ("Data Analytics", re.compile(r"data analytics|data\s*(?:&|and)\s*analytics|дата-аналитик|веб-аналитик|аналитик базы данных", re.I)),
    ("Frontend", re.compile(r"\bfront[\s-]?end\b", re.I)),
    ("Backend", re.compile(r"\bback[\s-]?end\b", re.I)),
    ("fullstack", re.compile(r"\bfull[\s-]?stack\b", re.I)),
    ("QA", re.compile(r"\bqa\s+engineer\b|\bqa\s+автоматизатор\b|\bqa\s+инженер\b|test automation|тестировщик|автоматизатор тестирования|\bquality assurance engineer\b|\bsdet\b", re.I)),
    ("Android", re.compile(r"\bandroid\b", re.I)),
    ("iOS", re.compile(r"\bios\b", re.I)),
    ("1C", re.compile(r"\b1c\b|1с", re.I)),
    ("SAP", re.compile(r"\bsap\b", re.I)),
    ("Bitrix", re.compile(r"\bbitrix\b", re.I)),
    ("Security", re.compile(r"information security|infosec|cybersecurity|кибербезопас|информационн(?:ой|ая)\s+безопас", re.I)),
    ("System Administration", re.compile(r"system administrator|sysadmin|системный администратор|администратор сервер", re.I)),
    ("System Analysis", re.compile(r"system analyst|системный аналитик", re.I)),
    ("Business Analysis", re.compile(r"business analyst|бизнес-аналитик|аналитик бизнес", re.I)),
    ("Unity", re.compile(r"\bunity\b", re.I)),
    ("SQL", re.compile(r"\bsql\b", re.I)),
    ("PostgreSQL", re.compile(r"\bpostgres(?:ql)?\b", re.I)),
    ("Redis", re.compile(r"\bredis\b", re.I)),
    ("Kafka", re.compile(r"\bkafka\b", re.I)),
    ("Terraform", re.compile(r"\bterraform\b", re.I)),
    ("Linux", re.compile(r"\blinux\b", re.I)),
    ("Spring Boot", re.compile(r"\bspring(?:\s+boot)?\b", re.I)),
    ("React Native", re.compile(r"\breact\s+native\b", re.I)),
    ("Next.js", re.compile(r"\bnext(?:\.js)?\b", re.I)),
    ("GraphQL", re.compile(r"\bgraphql\b", re.I)),
]

IT_TITLE_PATTERN = re.compile(
    r"\b("
    r"developer|engineer|architect|programmer|qa|devops|sre|data|analyst|scientist|"
    r"frontend|backend|fullstack|mobile|android|ios|cto|tech lead|team lead|"
    r"разработчик|инженер|архитектор|аналитик|тестировщик|системный администратор|администратор бд|администратор баз|администратор сервер|"
    r"девопс|дата|программист|тимлид|лид|unity|security|bi|sysadmin"
    r")\b",
    re.I,
)

NON_IT_TITLE_PATTERN = re.compile(
    r"\b("
    r"курьер|водитель|охранник|уборщ|грузчик|кладовщик|санитар|сиделка|"
    r"официант|бармен|повар|кассир|фармацевт|товаровед|геолог|сварщик|"
    r"прораб|логопед|массажист|ветеринар|агроном|зоотехник|риелтор|"
    r"нотариус|архивариус|библиотекар|делопроизводитель|воспитател|"
    r"переводчик|смм|smm.менеджер|"
    r"оператор 1|оператор производства|"
    r"welding engineer|hse engineer|rf.engineer|"
    r"финансовый аналитик|финансовый менеджер|экономист-аналитик|"
    r"офис.менеджер|помощник бухгалтера|ассистент коммерческого|"
    r"менеджер по кадрам|менеджер по продажам|"
    r"преподаватель по бухгалтерск|методолог.*hr|"
    r"специалист по лабораторному|сервисный инженер.*ремонт|"
    r"супервайзер по обеспечению и контролю|"
    r"инженер.{0,5}(асутп|асу тп|геотехн|схемотехн|телемеханик|нормирован)|"
    r"инженер по качеству в|инженер по контролю качества \(ов|"
    r"администратор (магазин|торгов|фитнес|стоматолог|балетн|по работе с клиент)|"
    r"аналитик по продажам|аналитик регулирования|аналитик по мониторингу цб|"
    r"аналитик отдела экономическ|qa\/qc|qc\/qa"
    r")",
    re.I,
)

GENERIC_ONLY_SKILLS = {
    "Backend",
    "Frontend",
    "fullstack",
    "QA",
    "DevOps",
    "Android",
    "iOS",
    "Security",
    "System Administration",
}


def _is_relevant_vacancy(title: str, skills: list[str]) -> bool:
    if NON_IT_TITLE_PATTERN.search(title):
        return False
    if any(skill in SKILL_CATEGORY_MAP for skill in skills):
        return True
    return bool(IT_TITLE_PATTERN.search(title))
