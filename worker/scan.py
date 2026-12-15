import json
import os
import re
import html
import time
import requests

HH_API = "https://api.hh.ru/vacancies"
HH_HEADERS = {
    "User-Agent": "ChelyabinskJobsBot/2.3 (contact: jobs-bot@users.noreply.github.com)",
    "Accept": "application/json"
}
SEARCHES = [
    "подработка", "ежедневная оплата", "ежедневные выплаты",
    "оплата после смены", "свободный график", "гибкий график",
    "сменная оплата", "работа без опыта", "без опыта"
]


def clean(value):
    value = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    return re.sub(r"\s+", " ", value).strip()


def main():
    session = requests.Session()
    session.headers.update(HH_HEADERS)
    vacancies = {}
    successful_queries = 0

    for term in SEARCHES:
        for page in range(2):
            params = {
                "area": "104",
                "per_page": 50,
                "page": page,
                "order_by": "publication_time",
                "text": term
            }
            response = None
            for attempt in range(3):
                try:
                    response = session.get(HH_API, params=params, timeout=30)
                    if response.status_code in (429, 500, 502, 503, 504):
                        time.sleep(2 * (attempt + 1))
                        continue
                    response.raise_for_status()
                    break
                except requests.RequestException as exc:
                    if attempt == 2:
                        body = response.text[:400] if response is not None else ""
                        print(f"HH API error '{term}' page {page}: {exc}; body={body}")
                        response = None
                    else:
                        time.sleep(2 * (attempt + 1))
            if response is None or response.status_code >= 400:
                continue

            try:
                data = response.json()
            except ValueError:
                print(f"HH returned invalid JSON for '{term}' page {page}")
                continue

            successful_queries += 1
            items = data.get("items") or []
            print(f"HH '{term}' page {page}: {len(items)} vacancies; total={data.get('found', 0)}")
            for v in items:
                vid = str(v.get("id") or "")
                if not vid:
                    continue
                salary = v.get("salary") or {}
                salary_from = salary.get("from") or 0
                salary_to = salary.get("to") or 0
                currency = salary.get("currency") or "RUR"
                if salary_from and salary_to:
                    salary_text = f"{salary_from:,}–{salary_to:,} {currency}".replace(",", " ")
                elif salary_from:
                    salary_text = f"от {salary_from:,} {currency}".replace(",", " ")
                elif salary_to:
                    salary_text = f"до {salary_to:,} {currency}".replace(",", " ")
                else:
                    salary_text = "Зарплата не указана"

                snippet = v.get("snippet") or {}
                description = clean(" ".join([
                    snippet.get("requirement") or "",
                    snippet.get("responsibility") or ""
                ]))
                title = clean(v.get("name"))
                schedule = clean((v.get("schedule") or {}).get("name"))
                employment = clean((v.get("employment") or {}).get("name"))
                experience = clean((v.get("experience") or {}).get("name"))
                searchable = (title + " " + description + " " + schedule + " " + term).lower().replace("ё", "е")
                phones = ((v.get("contacts") or {}).get("phones") or [])
                phone = next((p.get("number", "") for p in phones if p.get("number")), "")
                vacancies[vid] = {
                    "id": vid,
                    "title": title or "Вакансия без названия",
                    "employer": (v.get("employer") or {}).get("name", "Работодатель"),
                    "salary": salary_text,
                    "salary_from": salary_from,
                    "salary_to": salary_to,
                    "currency": currency,
                    "schedule": schedule,
                    "employment": employment,
                    "experience": experience,
                    "description": description,
                    "url": v.get("alternate_url") or v.get("url") or "",
                    "phone": phone,
                    "published": v.get("published_at") or "",
                    "city": ((v.get("area") or {}).get("name") or "Челябинск"),
                    "daily_payment": any(x in searchable for x in ["ежедневн", "каждый день", "после смены", "в конце смены", "сразу после смены"]),
                    "flexible": any(x in searchable for x in ["гибкий график", "свободный график", "по желанию", "самостоятельно выбира"]),
                    "search_query": term,
                    "source": "HeadHunter"
                }

            if len(items) < 50:
                break

    if successful_queries == 0:
        raise RuntimeError("Все запросы к HeadHunter завершились ошибкой. Старую ленту не перезаписываю.")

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
        f.write("\n".join(x["id"] for x in found[:2000]))

    print(f"Successful HH queries: {successful_queries}/{len(SEARCHES) * 2}")
    print(f"Found {len(found)} unique vacancies, {len(new)} new")
    if found:
        print("Newest:", [(x["title"], x["employer"]) for x in found[:5]])

    if new and os.getenv("FCM_SERVICE_ACCOUNT"):
        send_push(new[:5])


def send_push(items):
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    creds_info = json.loads(os.environ["FCM_SERVICE_ACCOUNT"])
    creds = service_account.Credentials.from_service_account_info(
        creds_info, scopes=["https://www.googleapis.com/auth/firebase.messaging"]
    )
    creds.refresh(Request())
    project = creds_info["project_id"]
    for v in items:
        payload = {"message": {
            "topic": "chelyabinsk-jobs",
            "notification": {
                "title": "Новая вакансия: " + v["title"][:90],
                "body": (v["employer"] + " • " + v["salary"])[:160]
            },
            "data": {"url": v["url"]}
        }}
        response = requests.post(
            f"https://fcm.googleapis.com/v1/projects/{project}/messages:send",
            headers={"Authorization": "Bearer " + creds.token, "Content-Type": "application/json"},
            json=payload, timeout=20
        )
        print("FCM", response.status_code, response.text[:200])


if __name__ == "__main__":
    main()
