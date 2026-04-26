import json
from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    POSTGRES_DSN: str
    REDIS_URL: str
    ECHO_SQL: bool = False

    GROQ_API_KEY: str
    GROQ_CHAT_MODEL: str = "llama-3.1-8b-instant"
    GROQ_PARSE_MODEL: str = "llama-3.3-70b-versatile"
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    JWT_COOKIE_NAME: str = "access_token"
    JWT_COOKIE_SECURE: bool = False
    JWT_COOKIE_SAMESITE: str = "lax"
    JWT_COOKIE_DOMAIN: str | None = None

    CORS_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "https://jai.montegroup.kz",
    ]
    CURRENCY_USD_TO_KZT: float = 450.0
    CURRENCY_RUB_TO_KZT: float = 2.2

    HH_API_BASE: str = "https://api.hh.ru"
    HH_AREA_KAZAKHSTAN: int = 160
    TELEGRAM_API_ID: int = 0
    TELEGRAM_API_HASH: str = ""
    TELEGRAM_SESSION_PATH: str = "/app/data/tg_session"
    TELEGRAM_CHANNELS: Annotated[list[str], NoDecode] = [
        "@workitkz",
        "@devkz_jobs",
        "@it_jobs_kz",
        "@ml_jobs_kz",
        "@itvacancykz",
        "@jobkz_1",
    ]

    @field_validator("CORS_ORIGINS", "TELEGRAM_CHANNELS", mode="before")
    @classmethod
    def parse_list_settings(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                return json.loads(stripped)
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @field_validator("JWT_COOKIE_SAMESITE")
    @classmethod
    def validate_samesite(cls, value: str) -> str:
        normalized = value.lower()
        if normalized not in {"lax", "strict", "none"}:
            raise ValueError("JWT_COOKIE_SAMESITE must be one of: lax, strict, none")
        return normalized


settings = Settings()
