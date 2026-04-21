from pydantic import BaseModel


class SkillCount(BaseModel):
    skill: str
    count: int


class LabeledCount(BaseModel):
    label: str
    count: int


class SkillGroup(BaseModel):
    category: str
    label: str
    items: list[SkillCount]


class SalaryBySkill(BaseModel):
    skill: str
    avg_salary_kzt: int
    vacancy_count: int


class MonthlyTrend(BaseModel):
    month: str
    count: int


class RegionStat(BaseModel):
    region: str
    vacancy_count: int
    with_salary: int
    without_salary: int
    avg_salary_kzt: int


class CompanyStat(BaseModel):
    company: str
    vacancy_count: int
    with_salary: int
    without_salary: int
    avg_salary_kzt: int


class Summary(BaseModel):
    total_vacancies: int
    with_salary: int
    hh_vacancies: int
    telegram_vacancies: int
