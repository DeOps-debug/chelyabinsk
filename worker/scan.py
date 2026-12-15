import json, os, re, html
import requests

API = "https://opendata.trudvsem.ru/api/v1/vacancies/region/74"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; ChelyabinskJobsBot/2.1; +https://github.com/DeOps-debug/chelyabinsk)"}
SEARCHES = [
    "подработка", "ежедневная оплата", "ежедневные выплаты",
    "оплата после смены", "свободный график", "гибкий график",
    "сменная оплата", "работа без опыта"
]

def clean(value):
    value = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    return re.sub(r"\\s+", " ", value).strip()

def as_int(value):
    try:
        return int(float(str(value).replace(" ", "").replace(",", ".")))
    except (TypeError, ValueError):
        return 0

def main():
    session = requests.Session()
    session.headers.update(HEADERS)
    vacancies = {}
    for term in SEARCHES:
        for offset in (0, 100):
            try:
                response = session.get(API, params={"text": term, "limit": 100, "offset": offset}, timeout=35)
                response.raise_for_status()
                data = response.json()
                if str(data.get("status", "200")) != "200":
                    print(f"Trudvsem API status for '{term}': {data.get('status')} {data.get('meta')}")
                    continue
            except Exception as exc:
                print(f"Trudvsem API error for '{term}' offset {offset}: {exc}; response={getattr(getattr(exc, 'response', None), 'text', '')[:300]}")
                continue
            rows = ((data.get("results") or {}).get("vacancies") or [])
            for row in rows:
                v = row.get("vacancy") or row
                vid = str(v.get("id") or v.get("vacancyId") or v.get("vacancy_id") or "")
                if not vid:
                    continue
                title = clean(v.get("job-name") or v.get("job_name") or v.get("name"))
                employer = clean((v.get("company") or {}).get("name") if isinstance(v.get("company"), dict) else v.get("company"))
                salary_from = as_int(v.get("salary_min") or v.get("salary-from") or v.get("salary_from"))
                salary_to = as_int(v.get("salary_max") or v.get("salary-to") or v.get("salary_to"))
                currency = v.get("currency") or "RUR"
                if salary_from and salary_to:
                    salary_text = f"{salary_from:,}–{salary_to:,} ₽".replace(",", " ")
                elif salary_from:
                    salary_text = f"от {salary_from:,} ₽".replace(",", " ")
                elif salary_to:
                    salary_text = f"до {salary_to:,} ₽".replace(",", " ")
                else:
                    salary_text = "Зарплата не указана"
                schedule = clean(v.get("schedule") or v.get("schedule_name"))
                employment = clean(v.get("employment") or v.get("employment_type"))
                experience = clean(v.get("experience") or v.get("experience_name"))
                duty = clean(v.get("duty") or v.get("description") or v.get("vacancy-description"))
                region = v.get("region") or {}
                city = clean(region.get("name") if isinstance(region, dict) else region) or "Челябинская область"
                published = str(v.get("creation-date") or v.get("creation_date") or v.get("published_at") or "")
                url = v.get("vac_url") or v.get("url") or ""
                if url and url.startswith("/"):
                    url = "https://trudvsem.ru" + url
                searchable = (title + " " + duty + " " + schedule + " " + term).lower().replace("ё", "е")
                vacancies[vid] = {
                    "id": vid, "title": title or "Вакансия без названия",
                    "employer": employer or "Работодатель не указан",
                    "salary": salary_text, "salary_from": salary_from, "salary_to": salary_to,
                    "currency": currency, "schedule": schedule, "employment": employment,
                    "experience": experience, "description": duty, "url": url,
                    "phone": "", "published": published, "city": city,
                    "daily_payment": any(x in searchable for x in ["ежедневн", "каждый день", "после смены", "в конце смены", "сразу после смены"]),
                    "flexible": any(x in searchable for x in ["гибкий график", "свободный график", "по желанию", "самостоятельно выбира"]),
                    "search_query": term, "source": "Работа России"
                }
    found = sorted(vacancies.values(), key=lambda x: x["published"], reverse=True)[:500]
    for path in ("jobs.json", "docs/jobs.json"):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(found, f, ensure_ascii=False, indent=2)
    old = set()
    if os.path.exists("previous_ids.txt"):
        with open("previous_ids.txt", encoding="utf-8") as f:
            old = set(f.read().splitlines())
    new = [x for x in found if x["id"] not in old]
    with open("previous_ids.txt", "w", encoding="utf-8") as f:
        f.write("\\n".join(x["id"] for x in found[:2000]))
    print(f"Source: trudvsem.ru; search queries: {len(SEARCHES)}")
    print(f"Found {len(found)} unique vacancies, {len(new)} new")
    if new:
        print("Newest:", [(x["title"], x["employer"]) for x in new[:5]])

if __name__ == "__main__":
    main()
