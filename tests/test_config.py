from __future__ import annotations

from importlib import import_module


def test_settings_parse_comma_separated_lists(monkeypatch) -> None:
    monkeypatch.setenv("POSTGRES_DSN", "postgresql+asyncpg://user:pass@localhost/db")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("JWT_SECRET", "secret")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000,https://stack.kz")
    monkeypatch.setenv("TELEGRAM_CHANNELS", "@one,@two")

    settings = import_module("app.core.config").Settings()

    assert settings.CORS_ORIGINS == ["http://localhost:3000", "https://stack.kz"]
    assert settings.TELEGRAM_CHANNELS == ["@one", "@two"]


def test_settings_validate_cookie_samesite(monkeypatch) -> None:
    monkeypatch.setenv("POSTGRES_DSN", "postgresql+asyncpg://user:pass@localhost/db")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("JWT_SECRET", "secret")
    monkeypatch.setenv("JWT_COOKIE_SAMESITE", "Strict")

    settings = import_module("app.core.config").Settings()

    assert settings.JWT_COOKIE_SAMESITE == "strict"
