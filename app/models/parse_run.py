from datetime import datetime

from sqlalchemy import Integer, String, Text
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.mixins import Base, CreatedUpdatedMixin, UUIDMixin


class ParseRun(UUIDMixin, CreatedUpdatedMixin, Base):
    __tablename__ = "parse_runs"

    parse_type: Mapped[str] = mapped_column(String(20), nullable=False, default="hh")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    started_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    vacancies_fetched: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
