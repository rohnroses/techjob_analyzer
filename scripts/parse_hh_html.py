from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from dataclasses import asdict, dataclass
from html import unescape
from pathlib import Path
from typing import Any

import requests

BASE_URL = "https://hh.kz"
SEARCH_PATH = "/search/vacancy"
INITIAL_STATE_TEMPLATE_ID = "HH-Lux-InitialState"
DEFAULT_TIMEOUT = 20
DEFAULT_SLEEP = 0.7
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
)
EXPERIENCE_MAP = {
    "noExperience": "Нет опыта",
    "between1And3": "От 1 года до 3 лет",
    "between3And6": "От 3 до 6 лет",
    "moreThan6": "Более 6 лет",
}


@dataclass
class Vacancy:
    vacancy_id: str
    name: str
    company: str
    area: str
    published_at: str | None
    salary_from: int | None
    salary_to: int | None
    salary_currency: str | None
    work_format: str | None
    work_schedule: str | None
    employment_form: str | None
    experience: str | None
    url: str | None
    description: str | None


class HHLuxParser:
    def __init__(self, timeout: int = DEFAULT_TIMEOUT, sleep_seconds: float = DEFAULT_SLEEP) -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            }
        )
        self.timeout = timeout
        self.sleep_seconds = sleep_seconds
        self.display_maps: dict[str, dict[str, str]] = {
            "employmentForm": {},
            "workFormats": {},
            "workingHours": {},
            "workScheduleByDays": {},
            "workExperience": dict(EXPERIENCE_MAP),
        }

    def fetch_search_page(self, query: str, area: int, page: int) -> dict[str, Any]:
        response = self.session.get(
            f"{BASE_URL}{SEARCH_PATH}",
            params={"text": query, "area": area, "page": page},
            timeout=self.timeout,
        )
        response.raise_for_status()
        state = self._extract_initial_state(response.text)
        self._update_display_maps(state)
        return state

    def fetch_vacancy_detail(self, vacancy_url: str) -> dict[str, Any] | None:
        response = self.session.get(vacancy_url, timeout=self.timeout)
        response.raise_for_status()
        state = self._extract_initial_state(response.text)
        self._update_display_maps(state)
        return state.get("vacancyView")

    def search(
        self,
        query: str,
        area: int,
        max_pages: int,
        fetch_details: bool,
        details_limit: int | None,
    ) -> list[Vacancy]:
        vacancies: list[Vacancy] = []
        seen_ids: set[str] = set()

        for page in range(max_pages):
            state = self.fetch_search_page(query=query, area=area, page=page)
            search_state = state["vacancySearchResult"]
            page_items = search_state.get("vacancies") or []
            total_results = search_state.get("totalResults")
            paging = search_state.get("paging") or {}
            last_page = ((paging.get("lastPage") or {}).get("page")) if paging else None

            print(
                f"Page {page + 1}: {len(page_items)} vacancies"
                + (f", total {total_results}" if total_results is not None else "")
            )

            if not page_items:
                break

            for item in page_items:
                vacancy_id = str(item.get("vacancyId"))
                if vacancy_id in seen_ids:
                    continue
                seen_ids.add(vacancy_id)

                detail = None
                should_fetch_detail = fetch_details and (
                    details_limit is None or len(vacancies) < details_limit
                )
                vacancy_url = ((item.get("links") or {}).get("desktop")) or None
                if should_fetch_detail and vacancy_url:
                    try:
                        detail = self.fetch_vacancy_detail(vacancy_url)
                    except requests.RequestException:
                        detail = None
                    time.sleep(self.sleep_seconds)

                vacancies.append(self._build_vacancy(item, detail))

            if last_page is not None and page >= last_page:
                break

            time.sleep(self.sleep_seconds)

        return vacancies

    def _extract_initial_state(self, html: str) -> dict[str, Any]:
        pattern = (
            rf'<template[^>]+id="{INITIAL_STATE_TEMPLATE_ID}"[^>]*>(.*?)</template>'
        )
        match = re.search(pattern, html, re.S)
        if not match:
            raise ValueError(f"Initial state template {INITIAL_STATE_TEMPLATE_ID!r} not found")
        return json.loads(unescape(match.group(1)))

    def _build_vacancy(self, item: dict[str, Any], detail: dict[str, Any] | None) -> Vacancy:
        compensation = item.get("compensation") or {}
        area = item.get("area") or {}
        company = item.get("company") or {}

        if detail:
            compensation = detail.get("compensation") or compensation
            area = detail.get("area") or area
            company = detail.get("company") or company

        return Vacancy(
            vacancy_id=str(item.get("vacancyId", "")),
            name=str((detail or item).get("name", "")),
            company=str(company.get("name", "")),
            area=str(area.get("name", "")),
            published_at=(detail or item).get("publicationDate") or item.get("creationTime"),
            salary_from=self._extract_salary_value(compensation, "from"),
            salary_to=self._extract_salary_value(compensation, "to"),
            salary_currency=self._extract_salary_currency(compensation),
            work_format=self._display_value("workFormats", (detail or item).get("workFormats")),
            work_schedule=self._display_value("workingHours", (detail or item).get("workingHours"))
            or self._display_value("workScheduleByDays", (detail or item).get("workScheduleByDays")),
            employment_form=self._display_value("employmentForm", (detail or item).get("employmentForm")),
            experience=self._display_value("workExperience", (detail or item).get("workExperience")),
            url=((detail or item).get("links") or item.get("links") or {}).get("desktop"),
            description=(detail or item).get("description"),
        )

    def _update_display_maps(self, state: dict[str, Any]) -> None:
        employment_dict = state.get("vacancyEmploymentFieldsDictionary") or {}
        for key in ("employmentForm", "workFormats", "workingHours", "workScheduleByDays"):
            for entry in employment_dict.get(key) or []:
                entry_id = entry.get("id")
                entry_text = entry.get("text")
                if isinstance(entry_id, str) and isinstance(entry_text, str):
                    self.display_maps[key][entry_id] = entry_text


    @staticmethod
    def _extract_salary_value(compensation: dict[str, Any], key: str) -> int | None:
        value = compensation.get(key)
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
        return None

    @staticmethod
    def _extract_salary_currency(compensation: dict[str, Any]) -> str | None:
        currency = compensation.get("currencyCode") or compensation.get("currency")
        if isinstance(currency, dict):
            return currency.get("code") or currency.get("name")
        return currency

    @staticmethod
    def _extract_named_value(value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            name = value.get("name")
            if isinstance(name, str):
                return name
            for nested in value.values():
                extracted = HHLuxParser._extract_named_value(nested)
                if extracted:
                    return extracted
        if isinstance(value, list):
            parts = [HHLuxParser._extract_named_value(item) for item in value]
            parts = [part for part in parts if part]
            if parts:
                return ", ".join(dict.fromkeys(parts))
        return None

    def _display_value(self, field: str, value: Any) -> str | None:
        parts = self._extract_codes(value)
        if not parts:
            return None
        mapped = [self.display_maps.get(field, {}).get(part, part) for part in parts]
        return ", ".join(dict.fromkeys(mapped))

    @staticmethod
    def _extract_codes(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            result: list[str] = []
            for item in value:
                result.extend(HHLuxParser._extract_codes(item))
            return result
        if isinstance(value, dict):
            result: list[str] = []
            for nested in value.values():
                result.extend(HHLuxParser._extract_codes(nested))
            return result
        return []


def write_json(path: Path, vacancies: list[Vacancy]) -> None:
    path.write_text(
        json.dumps([asdict(vacancy) for vacancy in vacancies], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def write_csv(path: Path, vacancies: list[Vacancy]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        fieldnames = list(Vacancy.__annotations__.keys())
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(asdict(vacancy) for vacancy in vacancies)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Parse HH vacancy search pages via embedded Lux state")
    parser.add_argument("query", help="Search query, for example 'Python developer'")
    parser.add_argument("--area", type=int, default=40, help="HH area id, default: 40 (Kazakhstan)")
    parser.add_argument("--pages", type=int, default=2, help="How many search pages to fetch")
    parser.add_argument(
        "--fetch-details",
        action="store_true",
        help="Open vacancy pages and include full description",
    )
    parser.add_argument(
        "--details-limit",
        type=int,
        default=10,
        help="Max number of vacancy pages to open when --fetch-details is enabled",
    )
    parser.add_argument(
        "--output-prefix",
        default="hh_lux_vacancies",
        help="Output file prefix without extension",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    max_pages = max(1, min(args.pages, 20))
    details_limit = None if args.details_limit < 0 else args.details_limit

    try:
        vacancies = HHLuxParser().search(
            query=args.query,
            area=args.area,
            max_pages=max_pages,
            fetch_details=args.fetch_details,
            details_limit=details_limit,
        )
    except requests.RequestException as exc:
        print(f"Request failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Parse failed: {exc}", file=sys.stderr)
        return 1

    json_path = Path(f"{args.output_prefix}.json")
    csv_path = Path(f"{args.output_prefix}.csv")
    write_json(json_path, vacancies)
    write_csv(csv_path, vacancies)

    print(f"Saved {len(vacancies)} vacancies")
    print(json_path)
    print(csv_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
