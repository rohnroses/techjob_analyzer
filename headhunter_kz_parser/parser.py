"""
Парсер вакансий HeadHunter Kazakhstan.

Использует публичное API HH: https://api.hh.kz/
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import requests

BASE_API_URL = "https://api.hh.kz"
DEFAULT_TIMEOUT = 30


@dataclass
class Vacancy:
    vacancy_id: str
    name: str
    employer: str
    area: str
    published_at: str
    salary_from: int | None
    salary_to: int | None
    salary_currency: str
    salary_gross: bool | None
    experience: str
    schedule: str
    employment: str
    url: str
    alternate_url: str
    snippet_requirement: str
    snippet_responsibility: str


class HHKZParser:
    def __init__(self, timeout: int = DEFAULT_TIMEOUT, user_agent: str | None = None) -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent
                or "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
                "Accept": "application/json",
            }
        )
        self.timeout = timeout

    def _get_json(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any] | list[Any]:
        url = f"{BASE_API_URL}{endpoint}"
        response = self.session.get(url, params=params, timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def resolve_area_id(self, area_name: str) -> str | None:
        areas = self._get_json("/areas")
        if not isinstance(areas, list):
            return None

        normalized_target = normalize(area_name)

        def walk(nodes: list[dict[str, Any]]) -> str | None:
            for node in nodes:
                name = str(node.get("name", ""))
                if normalize(name) == normalized_target:
                    return str(node.get("id", ""))

                children = node.get("areas") or []
                if children:
                    nested = walk(children)
                    if nested:
                        return nested
            return None

        return walk(areas)

    def search_vacancies(
        self,
        text: str,
        area_id: str | None,
        page_limit: int,
        per_page: int,
        period: int | None = None,
        only_with_salary: bool = False,
        sleep_seconds: float = 0.5,
    ) -> list[Vacancy]:
        vacancies: list[Vacancy] = []

        for page in range(page_limit):
            params: dict[str, Any] = {
                "text": text,
                "page": page,
                "per_page": per_page,
            }
            if area_id:
                params["area"] = area_id
            if period:
                params["period"] = period
            if only_with_salary:
                params["only_with_salary"] = "true"

            payload = self._get_json("/vacancies", params=params)
            if not isinstance(payload, dict):
                break

            items = payload.get("items") or []
            if not items:
                break

            for item in items:
                vacancies.append(self._build_vacancy(item))

            pages = int(payload.get("pages", 0))
            found = int(payload.get("found", 0))
            print(
                f"Страница {page + 1}: получено {len(items)} вакансий "
                f"(всего доступно: {found}, страниц: {pages})"
            )

            if page + 1 >= pages:
                break

            if page + 1 < page_limit:
                time.sleep(sleep_seconds)

        return vacancies

    @staticmethod
    def _build_vacancy(item: dict[str, Any]) -> Vacancy:
        salary = item.get("salary") or {}
        employer = item.get("employer") or {}
        area = item.get("area") or {}
        experience = item.get("experience") or {}
        schedule = item.get("schedule") or {}
        employment = item.get("employment") or {}
        snippet = item.get("snippet") or {}

        return Vacancy(
            vacancy_id=str(item.get("id", "")),
            name=str(item.get("name", "")),
            employer=str(employer.get("name", "")),
            area=str(area.get("name", "")),
            published_at=str(item.get("published_at", "")),
            salary_from=salary.get("from"),
            salary_to=salary.get("to"),
            salary_currency=str(salary.get("currency", "")) if salary else "",
            salary_gross=salary.get("gross"),
            experience=str(experience.get("name", "")),
            schedule=str(schedule.get("name", "")),
            employment=str(employment.get("name", "")),
            url=str(item.get("url", "")),
            alternate_url=str(item.get("alternate_url", "")),
            snippet_requirement=clean_html(str(snippet.get("requirement", ""))),
            snippet_responsibility=clean_html(str(snippet.get("responsibility", ""))),
        )


def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().casefold())


def clean_html(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value).replace("&nbsp;", " ").strip()


def save_json(vacancies: list[Vacancy], path: Path) -> None:
    with path.open("w", encoding="utf-8") as file:
        json.dump([asdict(vacancy) for vacancy in vacancies], file, ensure_ascii=False, indent=2)
    print(f"JSON сохранён: {path}")


def save_csv(vacancies: list[Vacancy], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        fieldnames = list(asdict(vacancies[0]).keys()) if vacancies else list(Vacancy.__annotations__.keys())
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(asdict(vacancy) for vacancy in vacancies)
    print(f"CSV сохранён: {path}")


def print_stats(vacancies: list[Vacancy]) -> None:
    print("\nСтатистика:")
    print(f"Всего вакансий: {len(vacancies)}")

    salaries = [value for vacancy in vacancies for value in (vacancy.salary_from, vacancy.salary_to) if value is not None]
    if salaries:
        print(f"Мин. зарплата: {min(salaries)}")
        print(f"Макс. зарплата: {max(salaries)}")

    top_areas: dict[str, int] = {}
    for vacancy in vacancies:
        key = vacancy.area or "Не указано"
        top_areas[key] = top_areas.get(key, 0) + 1

    for area, count in sorted(top_areas.items(), key=lambda item: item[1], reverse=True)[:5]:
        print(f"{area}: {count}")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Парсер вакансий HeadHunter Kazakhstan")
    parser.add_argument("query", help="Поисковый запрос, например Python developer")
    parser.add_argument(
        "--area",
        default="Казахстан",
        help="Регион или город в дереве hh.kz, по умолчанию Казахстан",
    )
    parser.add_argument("--pages", type=int, default=3, help="Сколько страниц обходить")
    parser.add_argument("--per-page", type=int, default=20, help="Сколько вакансий брать на странице")
    parser.add_argument(
        "--period",
        type=int,
        default=None,
        help="Период публикации в днях, например 7",
    )
    parser.add_argument(
        "--only-with-salary",
        action="store_true",
        help="Брать только вакансии с указанной зарплатой",
    )
    parser.add_argument(
        "--output-prefix",
        default="hh_kz_vacancies",
        help="Префикс выходных файлов",
    )
    return parser


def main() -> int:
    parser = build_arg_parser()
    args = parser.parse_args()

    page_limit = max(1, min(args.pages, 50))
    per_page = max(1, min(args.per_page, 100))

    client = HHKZParser()

    try:
        area_id = client.resolve_area_id(args.area) if args.area else None
        if args.area and not area_id:
            print(f"Регион '{args.area}' не найден в API hh.kz", file=sys.stderr)
            return 1

        print(f"Запрос: {args.query}")
        if args.area:
            print(f"Регион: {args.area} (id={area_id})")
        print(f"Страниц: {page_limit}, на странице: {per_page}\n")

        vacancies = client.search_vacancies(
            text=args.query,
            area_id=area_id,
            page_limit=page_limit,
            per_page=per_page,
            period=args.period,
            only_with_salary=args.only_with_salary,
        )
    except requests.RequestException as error:
        print(f"Ошибка сети/API: {error}", file=sys.stderr)
        return 2

    if not vacancies:
        print("Вакансии не найдены.")
        return 0

    output_prefix = Path(args.output_prefix)
    save_json(vacancies, output_prefix.with_suffix(".json"))
    save_csv(vacancies, output_prefix.with_suffix(".csv"))
    print_stats(vacancies)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
