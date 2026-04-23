from pydantic_settings import BaseSettings, SettingsConfigDict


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

    CORS_ORIGINS: list[str] = ["http://localhost:3000"]
    CURRENCY_USD_TO_KZT: float = 450.0
    CURRENCY_RUB_TO_KZT: float = 2.2

    HH_API_BASE: str = "https://api.hh.ru"
    HH_AREA_KAZAKHSTAN: int = 160
    TELEGRAM_API_ID: int = 0
    TELEGRAM_API_HASH: str = ""
    TELEGRAM_SESSION_PATH: str = "/app/data/tg_session"
    TELEGRAM_CHANNELS: list[str] = [
        "@workitkz",
        "@devkz_jobs",
        "@it_jobs_kz",
        "@ml_jobs_kz",
        "@itvacancykz",
        "@jobkz_1",
    ]


settings = Settings()
