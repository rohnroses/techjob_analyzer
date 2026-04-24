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
    median_salary_kzt: int
    min_salary_kzt: int
    max_salary_kzt: int
    vacancy_count: int


class SalaryBucket(BaseModel):
    bucket: str
    count: int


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


class SkillSalary(BaseModel):
    avg_salary_kzt: int
    median_salary_kzt: int
    min_salary_kzt: int
    max_salary_kzt: int
    vacancy_count: int


class SkillCompareItem(BaseModel):
    skill: str
    category: str | None
    vacancy_count: int
    avg_salary_kzt: int | None
    median_salary_kzt: int | None
    monthly_trend: list[MonthlyTrend]


class TrendingSkill(BaseModel):
    skill: str
    category: str | None
    current_count: int
    previous_count: int
    delta: int
    delta_pct: float


class SalaryCalcCompany(BaseModel):
    company: str
    vacancy_count: int
    avg_salary_kzt: int


class SalaryCalcResult(BaseModel):
    skill: str
    experience: str | None
    region: str | None
    avg_salary_kzt: int
    median_salary_kzt: int
    p25_salary_kzt: int
    p75_salary_kzt: int
    min_salary_kzt: int
    max_salary_kzt: int
    sample_count: int
    top_companies: list[SalaryCalcCompany]


class MissingSkill(BaseModel):
    skill: str
    co_occurrence: int
    extra_vacancies: int
    avg_salary_kzt: int | None
    priority_score: int


class SkillGapResult(BaseModel):
    total_vacancies: int
    matched_vacancies: int
    match_pct: float
    missing_skills: list[MissingSkill]


class SkillCard(BaseModel):
    skill: str
    category: str | None
    total_vacancies: int
    salary: SkillSalary | None
    top_regions: list[RegionStat]
    top_companies: list[CompanyStat]
    experience_distribution: list[LabeledCount]
    employment_distribution: list[LabeledCount]
    monthly_trend: list[MonthlyTrend]
    related_skills: list[SkillCount]
