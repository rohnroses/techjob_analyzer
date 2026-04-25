from __future__ import annotations

from importlib import import_module

from fastapi import Response


def _prepare_env(monkeypatch) -> None:
    monkeypatch.setenv("POSTGRES_DSN", "postgresql+asyncpg://user:pass@localhost/db")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("JWT_SECRET", "secret")
    monkeypatch.setenv("JWT_COOKIE_NAME", "session")


def test_auth_cookie_helpers_set_and_clear_cookie(monkeypatch) -> None:
    _prepare_env(monkeypatch)
    import_module("bcrypt")
    security = import_module("app.security")
    response = Response()

    security.set_auth_cookie(response, "token-123")
    cookies = "\n".join(response.raw_headers[i][1].decode() for i in range(len(response.raw_headers)))

    assert "session=token-123" in cookies
    assert "HttpOnly" in cookies

    clear_response = Response()
    security.clear_auth_cookie(clear_response)
    cleared_headers = "\n".join(clear_response.raw_headers[i][1].decode() for i in range(len(clear_response.raw_headers)))

    assert "session=" in cleared_headers
    assert "Max-Age=0" in cleared_headers or "expires=" in cleared_headers.lower()
