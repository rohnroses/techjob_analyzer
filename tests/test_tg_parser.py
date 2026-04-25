from app.services.tg_parser import (
    _fallback_extract_vacancy_data,
    _looks_like_it_vacancy,
    _parse_retry_after_seconds,
)


def test_parse_retry_after_seconds_supports_seconds() -> None:
    error = Exception("Please try again in 3.58s.")
    assert _parse_retry_after_seconds(error) == 4.58


def test_parse_retry_after_seconds_supports_minutes() -> None:
    error = Exception("Please try again in 9m43.2s.")
    assert _parse_retry_after_seconds(error) == 30.0


def test_fallback_extracts_structured_it_vacancy() -> None:
    text = """
    #вакансия #астана #python
    Должность: Backend-разработчик (Python)
    Компания: AML Academy
    Город: Астана
    Оплата: 820 000 — 1 200 000 ₸
    Что делать: FastAPI, PostgreSQL, Redis, Kafka
    """

    data = _fallback_extract_vacancy_data(text)

    assert data is not None
    assert data["title"] == "Backend-разработчик (Python)"
    assert data["company"] == "AML Academy"
    assert data["area_name"] == "Астана"
    assert data["currency"] == "KZT"
    assert data["salary_from"] == 820000
    assert data["salary_to"] == 1200000
    assert "Python" in (data["skills"] or [])
    assert data["employment"] is None or data["employment"] == "FULL"


def test_fallback_rejects_non_it_vacancy() -> None:
    text = """
    #вакансия
    Должность: Главный бухгалтер
    Компания: Freedom Travel
    Город: Алматы
    """

    assert _looks_like_it_vacancy(text) is False
    assert _fallback_extract_vacancy_data(text) is None
