import asyncio
from statistics import mean, median

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.deps import CurrentUser, DbDep
from app.models.user_profile import UserProfile
from app.schemas.analytics import MissingSkill, SalaryCalcCompany, SalaryCalcResult, SkillGapResult
from app.schemas.profile import (
    BestRegion,
    MarketPositionOut,
    ProfileScoreBreakdown,
    SalaryPercentile,
    TrendingMissingSkill,
    UserProfileIn,
    UserProfileOut,
)
from app.services.analytics import (
    get_region_stats,
    get_salary_by_skill,
    get_salary_calc,
    get_skill_gap,
    get_top_skills,
)

router = APIRouter(prefix="/me", tags=["profile"])


@router.get("/profile", response_model=UserProfileOut)
async def get_profile(db: DbDep, current_user: CurrentUser):
    result = await db.execute(select(UserProfile).where(UserProfile.user_id == current_user.id))
    profile = result.scalar_one_or_none()
    if not profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")
    return profile


@router.post("/profile", response_model=UserProfileOut)
async def upsert_profile(body: UserProfileIn, db: DbDep, current_user: CurrentUser):
    result = await db.execute(select(UserProfile).where(UserProfile.user_id == current_user.id))
    profile = result.scalar_one_or_none()

    if profile:
        profile.skills = body.skills
        profile.experience_level = body.experience_level
        profile.salary_expectation = body.salary_expectation
        profile.target_role = body.target_role
    else:
        profile = UserProfile(
            user_id=current_user.id,
            skills=body.skills,
            experience_level=body.experience_level,
            salary_expectation=body.salary_expectation,
            target_role=body.target_role,
        )
        db.add(profile)

    await db.commit()
    await db.refresh(profile)
    return profile


@router.get("/market-position", response_model=MarketPositionOut)
async def get_market_position(db: DbDep, current_user: CurrentUser):
    result = await db.execute(select(UserProfile).where(UserProfile.user_id == current_user.id))
    profile = result.scalar_one_or_none()

    empty = UserProfileOut(skills=[], experience_level=None, salary_expectation=None, target_role=None)
    if not profile or not profile.skills:
        return MarketPositionOut(
            profile=empty,
            has_profile=False,
            score=None,
            skill_gap=None,
            salary_estimates=[],
            trending_missing_skills=[],
            salary_percentile=None,
            best_region=None,
        )

    (
        skill_gap_data,
        salary_estimates,
        regions_raw,
        market_skills_raw,
        market_salary_raw,
    ) = await asyncio.gather(
        get_skill_gap(db, profile.skills),
        _fetch_salary_estimates(db, profile),
        get_region_stats(db, skill=profile.skills[0]),
        get_top_skills(db, limit=200),
        get_salary_by_skill(db, limit=200),
    )

    missing_list = [
        MissingSkill(**s) if isinstance(s, dict) else s
        for s in skill_gap_data.get("missing_skills", [])
    ]
    skill_gap = SkillGapResult(
        total_vacancies=skill_gap_data["total_vacancies"],
        matched_vacancies=skill_gap_data["matched_vacancies"],
        match_pct=skill_gap_data["match_pct"],
        missing_skills=missing_list,
    )

    score = _compute_score(profile.skills, skill_gap, salary_estimates, market_skills_raw, market_salary_raw)
    trending_missing: list[TrendingMissingSkill] = []  # requires multi-month history
    salary_percentile = _compute_salary_percentile(profile.salary_expectation, salary_estimates)
    best_region = _compute_best_region(regions_raw, profile.skills[0])

    return MarketPositionOut(
        profile=UserProfileOut.model_validate(profile),
        has_profile=True,
        score=score,
        skill_gap=skill_gap,
        salary_estimates=salary_estimates,
        trending_missing_skills=trending_missing,
        salary_percentile=salary_percentile,
        best_region=best_region,
    )


# ── helpers ──────────────────────────────────────────────────────────────────

async def _fetch_salary_estimates(db, profile: UserProfile) -> list[SalaryCalcResult]:
    top_skills = profile.skills[:5]
    results = await asyncio.gather(
        *[get_salary_calc(db, skill, experience=profile.experience_level) for skill in top_skills],
        return_exceptions=True,
    )
    estimates = []
    for skill, raw in zip(top_skills, results):
        if isinstance(raw, Exception) or raw is None:
            continue
        companies = [
            SalaryCalcCompany(**c) if isinstance(c, dict) else c
            for c in raw.get("top_companies", [])
        ]
        estimates.append(SalaryCalcResult(
            skill=skill,
            experience=raw.get("experience"),
            region=raw.get("region"),
            avg_salary_kzt=raw["avg_salary_kzt"],
            median_salary_kzt=raw["median_salary_kzt"],
            p25_salary_kzt=raw["p25_salary_kzt"],
            p75_salary_kzt=raw["p75_salary_kzt"],
            min_salary_kzt=raw["min_salary_kzt"],
            max_salary_kzt=raw["max_salary_kzt"],
            sample_count=raw["sample_count"],
            top_companies=companies,
        ))
    return estimates


def _compute_score(
    user_skills: list[str],
    skill_gap: SkillGapResult,
    salary_estimates: list[SalaryCalcResult],
    market_skills_raw: list[dict],
    market_salary_raw: list[dict],
) -> ProfileScoreBreakdown:

    # ── 1. Demand score (0–100) via percentile rank ───────────────────────
    # Each user skill is ranked in the full market demand distribution.
    # Adding a skill above the median raises the score, below lowers it — fair.
    demand_map = {row["skill"]: row["count"] for row in market_skills_raw}
    all_counts = sorted(row["count"] for row in market_skills_raw)
    n_market = len(all_counts)

    def _demand_pct(count: int) -> float:
        return sum(1 for c in all_counts if c <= count) / n_market * 100 if n_market else 0

    user_demand_pcts = [_demand_pct(demand_map[s]) for s in user_skills if s in demand_map]
    demand_score = round(mean(user_demand_pcts)) if user_demand_pcts else 0
    market_avg_demand = int(mean(all_counts)) if all_counts else 0
    user_avg_demand = int(mean(demand_map.get(s, 0) for s in user_skills)) if user_skills else 0

    # ── 2. Salary score (0–100) via percentile rank ───────────────────────
    # Each user skill is ranked in the full market salary distribution.
    all_sal_medians = sorted(
        row["median_salary_kzt"] for row in market_salary_raw if row.get("median_salary_kzt")
    )
    n_sal = len(all_sal_medians)

    def _salary_pct(sal: int) -> float:
        return sum(1 for s in all_sal_medians if s <= sal) / n_sal * 100 if n_sal else 0

    user_salary_pcts = [_salary_pct(e.median_salary_kzt) for e in salary_estimates if e.median_salary_kzt]
    salary_score = round(mean(user_salary_pcts)) if user_salary_pcts else 0
    market_median_salary = int(median(all_sal_medians)) if all_sal_medians else 0
    user_median_salary = int(mean(e.median_salary_kzt for e in salary_estimates)) if salary_estimates else 0

    # ── 3. Coverage score (0–100) ─────────────────────────────────────────
    coverage_score = round(skill_gap.match_pct)

    # ── Weighted total (Demand 35% · Salary 35% · Coverage 30%) ──────────
    # Momentum excluded — requires multi-month history not yet available.
    total = round(
        demand_score   * 0.35 +
        salary_score   * 0.35 +
        coverage_score * 0.30
    )

    return ProfileScoreBreakdown(
        total=min(100, max(0, total)),
        demand=demand_score,
        salary=salary_score,
        coverage=coverage_score,
        market_avg_demand=market_avg_demand,
        user_avg_demand=user_avg_demand,
        market_median_salary=market_median_salary,
        user_median_salary=user_median_salary,
        user_skills_count=len(user_skills),
    )



def _compute_salary_percentile(
    expectation: int | None,
    estimates: list[SalaryCalcResult],
) -> SalaryPercentile | None:
    if not expectation or not estimates:
        return None
    p25_vals = [e.p25_salary_kzt for e in estimates if e.p25_salary_kzt]
    median_vals = [e.median_salary_kzt for e in estimates if e.median_salary_kzt]
    p75_vals = [e.p75_salary_kzt for e in estimates if e.p75_salary_kzt]
    if not median_vals:
        return None
    market_p25 = int(mean(p25_vals)) if p25_vals else 0
    market_median = int(mean(median_vals))
    market_p75 = int(mean(p75_vals)) if p75_vals else 0

    if expectation < market_p25:
        assessment = "below"
    elif expectation <= market_p75:
        assessment = "market"
    else:
        assessment = "above"

    return SalaryPercentile(
        expectation=expectation,
        market_p25=market_p25,
        market_median=market_median,
        market_p75=market_p75,
        assessment=assessment,
    )


def _compute_best_region(regions_raw: list[dict], primary_skill: str) -> BestRegion | None:
    if not regions_raw:
        return None
    top = max(regions_raw, key=lambda r: r["vacancy_count"])
    return BestRegion(
        region=top["region"],
        vacancy_count=top["vacancy_count"],
        avg_salary_kzt=top.get("avg_salary_kzt", 0),
        skill=primary_skill,
    )
