# HeadHunter KZ Parser

Простой CLI-парсер вакансий с `hh.kz` через публичное API `api.hh.kz`.

## Установка

```bash
cd /home/kaishi/Project/headhunter_kz_parser
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Примеры запуска

```bash
python3 parser.py "python developer"
python3 parser.py "data analyst" --area Алматы --pages 5 --per-page 50
python3 parser.py "golang" --area Астана --period 7 --only-with-salary
```

После запуска создаются:

- `hh_kz_vacancies.json`
- `hh_kz_vacancies.csv`

Можно задать свой префикс:

```bash
python3 parser.py "backend" --output-prefix backend_jobs
```
