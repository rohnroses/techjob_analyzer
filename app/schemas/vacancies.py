import uuid
from datetime import datetime

from pydantic import BaseModel


class VacancyOut(BaseModel):
    id: uuid.UUID
    source: str
    tg_channel: str | None
    hh_id: str | None
    title: str
    company: str | None
    salary_from: int | None
    salary_to: int | None
    currency: str | None
    area_name: str | None
    skills: list[str] | None
    experience: str | None
    employment: str | None
    published_at: datetime | None

    model_config = {"from_attributes": True}
