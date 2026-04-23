import uuid
from datetime import datetime

from pydantic import BaseModel


class ParseRunOut(BaseModel):
    id: uuid.UUID
    parse_type: str
    status: str
    vacancies_fetched: int
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None

    model_config = {"from_attributes": True}


class TriggerResponse(BaseModel):
    task_id: str
    run_id: uuid.UUID
    status: str
