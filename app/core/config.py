from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    POSTGRES_DSN: str
    REDIS_URL: str
    ECHO_SQL: bool = False

    GROQ_API_KEY: str
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    HH_API_BASE: str = "https://api.hh.ru"
    HH_AREA_KAZAKHSTAN: int = 160


settings = Settings()
