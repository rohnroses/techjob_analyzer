from pydantic import BaseModel


class ParseRunOut(BaseModel):
    id: int
    parse_type: str
    status: str
    vacancies_fetched: int
    error: str | None

    model_config = {"from_attributes": True}


class TriggerResponse(BaseModel):
    task_id: str
    status: str
