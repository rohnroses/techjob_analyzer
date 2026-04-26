from pydantic import BaseModel, Field

from app.schemas.analytics import MissingSkill, SalaryCalcResult, SkillGapResult


class UserProfileIn(BaseModel):
    skills: list[str] = Field(default_factory=list, max_length=50)
    experience_level: str | None = None
    salary_expectation: int | None = Field(None, ge=0, le=10_000_000)
    target_role: str | None = Field(None, max_length=100)


class UserProfileOut(BaseModel):
    skills: list[str]
    experience_level: str | None
    salary_expectation: int | None
    target_role: str | None

    model_config = {"from_attributes": True}


class ProfileScoreBreakdown(BaseModel):
    total: int                  # 0–100 итоговый скор
    demand: int                 # 0–100 востребованность навыков
    salary: int                 # 0–100 зарплатный потенциал
    coverage: int               # 0–100 покрытие вакансий
    # контекст для интерпретации
    market_avg_demand: int      # средний спрос на навык по рынку (кол-во вакансий)
    user_avg_demand: int        # средний спрос на твои навыки
    market_median_salary: int   # медиана зарплат по рынку (KZT)
    user_median_salary: int     # твоя медиана по навыкам (KZT)
    user_skills_count: int      # всего навыков в профиле


class TrendingMissingSkill(BaseModel):
    skill: str
    delta: int
    delta_pct: float
    extra_vacancies: int
    avg_salary_kzt: int | None


class SalaryPercentile(BaseModel):
    expectation: int
    market_p25: int
    market_median: int
    market_p75: int
    assessment: str  # "below" | "market" | "above"


class BestRegion(BaseModel):
    region: str
    vacancy_count: int
    avg_salary_kzt: int
    skill: str


class MarketPositionOut(BaseModel):
    profile: UserProfileOut
    has_profile: bool
    score: ProfileScoreBreakdown | None
    skill_gap: SkillGapResult | None
    salary_estimates: list[SalaryCalcResult]
    trending_missing_skills: list[TrendingMissingSkill]
    salary_percentile: SalaryPercentile | None
    best_region: BestRegion | None
