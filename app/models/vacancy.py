from datetime import datetime

from sqlalchemy import Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.mixins import Base, CreatedUpdatedMixin, SoftDeleteMixin, UUIDMixin


class Vacancy(UUIDMixin, CreatedUpdatedMixin, SoftDeleteMixin, Base):
    __tablename__ = "vacancies"

    source: Mapped[str] = mapped_column(String(20), nullable=False, default="hh")
    source_id: Mapped[str | None] = mapped_column(String(100))
    tg_channel: Mapped[str | None] = mapped_column(String(100))
    hh_id: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    company: Mapped[str | None] = mapped_column(String(500))
    salary_from: Mapped[int | None] = mapped_column(Integer)
    salary_to: Mapped[int | None] = mapped_column(Integer)
    currency: Mapped[str | None] = mapped_column(String(10))
    area_name: Mapped[str | None] = mapped_column(String(200))
    skills: Mapped[list[str] | None] = mapped_column(ARRAY(String))
    description: Mapped[str | None] = mapped_column(Text)
    experience: Mapped[str | None] = mapped_column(String(100))
    employment: Mapped[str | None] = mapped_column(String(100))
    published_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
