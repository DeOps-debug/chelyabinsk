import json, os, re, html
from datetime import datetime, timezone
import requests

API = "https://api.hh.ru/vacancies"
HEADERS = {"HH-User-Agent": "ChelyabinskJobsBot/2.0 (vacancy alerts; contact: jobs-bot@users.noreply.github.com)", "User-Agent": "ChelyabinskJobsBot/2.0"}
SEARCHES = [
    "подработка",
    "ежедневная оплата",
    "ежедневные выплаты",
    "оплата после смены",
    "свободный график",
    "гибкий график",
    "сменная оплата",
    "работа без опыта",
]
def clean(value):
    value = html.unescape(re.sub(r"<[^>]+>", " ", value or ""))
    return re.sub(r"\\s+", " ", value).strip()

def main():
    session = requests.Session()
    session.headers.update(HEADERS)
    vacancies = {}
    for term in SEARCHES:
        for page in range(2):
            params = {
                "area": 104,
                "per_page": 50,
                "page": page,
                "order_by": "publication_time",
                "text": term,
            }
            try:
                response = session.get(API, params=params, timeout=30)
                response.raise_for_status()
                data = response.json()
            except Exception as exc:
                print(f"HH API error for '{term}' page {page}: {exc}; response={getattr(getattr(exc, 'response', None), 'text', '')[:500]}")
                continue
            for v in data.get("items", []):
                vid = str(v.get("id") or "")
                if not vid:
                    continue
                snippet = v.get("snippet") or {}
                description = clean(" ".join([snippet.get("requirement", ""), snippet.get("responsibility", "")]))
                title = clean(v.get("name"))
                schedule = (v.get("schedule") or {}).get("name", "")
                employment = (v.get("employment") or {}).get("name", "")
                experience = (v.get("experience") or {}).get("name", "")
                searchable = (title + " " + description + " " + schedule + " " + term).lower().replace("ё", "е")
                salary = v.get("salary") or {}
                salary_from, salary_to = salary.get("from"), salary.get("to")
                currency = salary.get("currency") or "RUR"
                if salary_from and salary_to:
                    salary_text = f"{salary_from:,}–{salary_to:,} {currency}".replace(",", " ")
                elif salary_from:
                    salary_text = f"от {salary_from:,} {currency}".replace(",", " ")
                elif salary_to:
                    salary_text = f"до {salary_to:,} {currency}".replace(",", " ")
                else:
                    salary_text = "Зарплата не указана"
                phones = ((v.get("contacts") or {}).get("phones") or [])
                phone = next((p.get("number", "") for p in phones if p.get("number")), "")
                vacancies[vid] = {
                    "id": vid,
                    "title": title,
                    "employer": (v.get("employer") or {}).get("name", "Работодатель"),
                    "salary": salary_text,
                    "salary_from": salary_from or 0,
                    "salary_to": salary_to or 0,
                    "currency": currency,
                    "schedule": schedule,
                    "employment": employment,
                    "experience": experience,
                    "description": description,
                    "url": v.get("alternate_url", ""),
                    "phone": phone,
                    "published": v.get("published_at", ""),
                    "city": ((v.get("area") or {}).get("name") or "Челябинск"),
                    "daily_payment": any(x in searchable for x in ["ежедневн", "каждый день", "после смены", "в конце смены", "сразу после смены"]),
                    "flexible": any(x in searchable for x in ["гибкий график", "свободный график", "по желанию", "самостоятельно выбира"]),
                    "search_query": term,
                }
    found = sorted(vacancies.values(), key=lambda x: x["published"], reverse=True)
    found = found[:300]
    with open("jobs.json", "w", encoding="utf-8") as f:
        json.dump(found, f, ensure_ascii=False, indent=2)
    with open("docs/jobs.json", "w", encoding="utf-8") as f:
        json.dump(found, f, ensure_ascii=False, indent=2)
    old = set()
    if os.path.exists("previous_ids.txt"):
        with open("previous_ids.txt", encoding="utf-8") as f:
            old = set(f.read().splitlines())
    new = [x for x in found if x["id"] not in old]
    with open("previous_ids.txt", "w", encoding="utf-8") as f:
        f.write("\\n".join(x["id"] for x in found[:1000]))
    if new and os.getenv("FCM_SERVICE_ACCOUNT"):
        send_push(new[:5])
    print(f"Search queries: {len(SEARCHES)}")
    print(f"Found {len(found)} unique vacancies, {len(new)} new")
    print("By schedule:", {s: sum(1 for x in found if x["schedule"] == s) for s in sorted({x["schedule"] for x in found})})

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
