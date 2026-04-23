from app.schemas.analytics import MonthlyTrend, SalaryBySkill, SkillCount, Summary
from app.schemas.auth import RegisterRequest, TokenResponse, UserResponse
from app.schemas.parser import ParseRunOut, TriggerResponse
from app.schemas.vacancies import VacancyOut

__all__ = [
    "RegisterRequest", "TokenResponse", "UserResponse",
    "ParseRunOut", "TriggerResponse",
    "SkillCount", "SalaryBySkill", "MonthlyTrend", "Summary",
    "VacancyOut",
]
