EXPERIENCE_LABELS = {
    "noExperience": "Нет опыта",
    "between1And3": "От 1 года до 3 лет",
    "between3And6": "От 3 до 6 лет",
    "moreThan6": "Более 6 лет",
}

EMPLOYMENT_LABELS = {
    "FULL": "Полная",
    "PART": "Частичная",
    "PROJECT": "Проектная",
    "FLY_IN_FLY_OUT": "Вахта",
    "SIDE_JOB": "Подработка",
}


def experience_label(value: str | None) -> str:
    if not value:
        return "Не указано"
    return EXPERIENCE_LABELS.get(value, value)


def employment_label(value: str | None) -> str:
    if not value:
        return "Не указано"
    return EMPLOYMENT_LABELS.get(value, value)
