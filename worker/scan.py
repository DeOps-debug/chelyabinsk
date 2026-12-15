import json
import os
import re
import html
import time
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timezone

BASE_URL = "http://opendata.trudvsem.ru/api/v1/vacancies"
REGION = "7400000000000"  # Челябинская область, код субъекта в формате API
HEADERS = {
    "User-Agent": "ChelyabinskJobs/1.0 (vacancy search aggregator)",
    "Accept": "application/json"
}
PAGE_SIZE = 100
MAX_PAGES = 1
TELEGRAM_CHANNELS = [x.strip().lstrip("@") for x in (os.getenv("TELEGRAM_CHANNELS") or "shchelyabinsk,ShabashkaChelyabinska").split(",") if x.strip()]  # публичные каналы
VK_COMMUNITIES = [x.strip() for x in (os.getenv("VK_COMMUNITIES") or "podrabotka74rus").split(",") if x.strip()]


def clean(value):
    if isinstance(value, dict):
        value = value.get("name") or value.get("content") or value.get("value") or ""
    if isinstance(value, list):
        value = " ".join(clean(x) for x in value)
    value = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    return re.sub(r"\s+", " ", value).strip()


def first(obj, *keys, default=""):
    for key in keys:
        value = obj.get(key) if isinstance(obj, dict) else None
        if value not in (None, ""):
            return value
    return default


def parse_vacancy(item):
    vac = item.get("vacancy", item) if isinstance(item, dict) else {}
    if not isinstance(vac, dict):
        return None
    vid = str(first(vac, "id", "vacancy_id", default="")).strip()
    title = clean(first(vac, "job-name", "profession", "name", default="Вакансия"))
    company = vac.get("company") or {}
    region = vac.get("region") or {}
    city = vac.get("town") or vac.get("city") or {}
    address = clean(first(vac, "address", "workplace", default=""))
    company_name = clean(first(company, "name", "company_name", default="Работодатель"))
    region_name = clean(first(region, "name", default="Челябинская область"))
    city_name = clean(first(city, "name", default="Челябинск"))
    salary_from = first(vac, "salary_min", "salary_from", default=0)
    salary_to = first(vac, "salary_max", "salary_to", default=0)
    try:
        salary_from = int(float(str(salary_from).replace(" ", "").replace(",", ".")))
    except (ValueError, TypeError):
        salary_from = 0
    try:
        salary_to = int(float(str(salary_to).replace(" ", "").replace(",", ".")))
    except (ValueError, TypeError):
        salary_to = 0
    currency = "₽"
    if salary_from and salary_to:
        salary_text = f"{salary_from:,}–{salary_to:,} {currency}".replace(",", " ")
    elif salary_from:
        salary_text = f"от {salary_from:,} {currency}".replace(",", " ")
    elif salary_to:
        salary_text = f"до {salary_to:,} {currency}".replace(",", " ")
    else:
        salary_text = "Зарплата не указана"

    requirement = vac.get("requirement") or {}
    if not isinstance(requirement, dict):
        requirement = {}
    conditions = vac.get("duty") or vac.get("vacancy_benefit") or ""
    schedule = clean(first(vac, "schedule", "work_schedule", "schedule_name", default=""))
    employment = clean(first(vac, "employment", "employment_type", default=""))
    experience = clean(first(requirement, "experience", default=first(vac, "experience", default="")))
    description = clean(" ".join([
        clean(first(vac, "仕事内容", "job_description", "description", "duty", default="")),
        clean(first(requirement, "qualification", "education", default="")),
        clean(conditions)
    ]))
    searchable = clean(" ".join([title, description, schedule, employment, conditions])).lower().replace("ё", "е")
    published = clean(first(vac, "date_modify", "date_create", "published_at", "creation_date", default=""))
    url = clean(first(vac, "vac_url", "url", "alternate_url", default=""))
    if not url and vid:
        url = "https://trudvsem.ru/vacancy/card/" + vid

    return {
        "id": vid or url or (title + company_name + published),
        "title": title,
        "employer": company_name,
        "salary": salary_text,
        "salary_from": salary_from,
        "salary_to": salary_to,
        "currency": "RUB",
        "schedule": schedule,
        "employment": employment,
        "experience": experience,
        "description": description[:3000],
        "url": url,
        "phone": clean(first(vac, "contact_phone", "phone", default="")),
        "published": published,
        "city": city_name if city_name else region_name,
        "daily_payment": any(x in searchable for x in ["ежедневн", "каждый день", "после смены", "в конце смены", "сразу после смены"]),
        "flexible": any(x in searchable for x in ["гибкий график", "свободный график", "по желанию", "самостоятельно выбира"]),
        "search_query": "региональная выгрузка",
        "source": "Работа России"
    }


def fetch_page(session, offset):
    url = f"{BASE_URL}/region/{REGION}"
    params = {"limit": PAGE_SIZE, "offset": offset}
    last_error = None
    for attempt in range(4):
        try:
            response = session.get(url, params=params, timeout=60, allow_redirects=True)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("API вернул не JSON-объект")
            return payload
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            print(f"Trudvsem offset={offset}, попытка {attempt + 1}: {exc}")
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Trudvsem API недоступен: {last_error}")



BLOCKED_TOKENS = [
    "яндекс доставка", "яндекс такси",
    "деливери клаб", "деливериклаб", "delivery club", "сбер доставка", "сбердоставка", "сбермаркет доставка",
    "озон фреш", "озонфреш", "ozon fresh"
]

def classify_and_filter(vacancy):
    title = clean(vacancy.get("title", "")).lower().replace("ё", "е")
    employer = clean(vacancy.get("employer", "")).lower().replace("ё", "е")
    description = clean(vacancy.get("description", "")).lower().replace("ё", "е")
    schedule = clean(vacancy.get("schedule", "")).lower().replace("ё", "е")
    employment = clean(vacancy.get("employment", "")).lower().replace("ё", "е")
    combined = " ".join([title, employer, description, schedule, employment]).replace(".", " ").replace("-", " ")

    blocked_match = next((name for name in BLOCKED_TOKENS if name in combined), None)
    if blocked_match:
        return None, blocked_match

    if PERMANENT_CUES.search(combined) or any(x in employment for x in ["полная занятость", "полный рабочий день"]):
        return None, "постоянная/полная занятость"

    if not GIG_CUES.search(combined):
        return None, "нет явного признака краткосрочной подработки"

    is_shift = bool(re.search(r"вахт\w*", combined))
    is_delivery = any(word in combined for word in ["курьер", "доставщик", "доставка", "доставлять", "экспедитор"])
    is_taxi = any(word in combined for word in ["такси", "водитель такси", "перевозка пассажиров"])
    kind = "Разовое задание" if re.search(r"разов\w* работ\w*|разов\w* задани\w*|на сегодня|на завтра|шабашк\w*|халтур\w*|на один день|на несколько часов", combined) else ("Смена" if re.search(r"оплат\w* за смену|после смены|в конце смены|на смену на один день", combined) else "Подработка")
    vacancy["work_format"] = "Вахта" if is_shift else ""
    vacancy["is_shift"] = is_shift
    vacancy["is_delivery"] = is_delivery
    vacancy["is_taxi"] = is_taxi
    vacancy["job_category"] = kind
    vacancy["kind"] = kind
    vacancy["is_gig"] = True
    vacancy["date_hint"] = "Сегодня" if "сегодня" in combined else ("Завтра" if "завтра" in combined else "Дата уточняется")
    return vacancy, None


GIG_CUES = re.compile(
    r"\b(подработк\w*|шабашк\w*|халтур\w*|разов\w* работ\w*|разов\w* задани\w*|"
    r"на сегодня|на завтра|на один день|на 1 день|на несколько часов|на пару часов|"
    r"оплат\w* за смену|после смены|в конце смены|ежедневн\w* оплат\w*|оплат\w* сразу|"
    r"временн\w* работ\w*|временн\w* подработк\w*|срочно на смену|на смену на один день)\b", re.I
)

GIG_POST_CUES = re.compile(
    r"\b(подработк\w*|шабашк\w*|халтур\w*|разов\w*|грузчик\w*|разгрузк\w*|погрузк\w*|"
    r"переезд\w*|сборк\w* мебел\w*|уборк\w*|промоутер\w*|инвентаризац\w*|выкладк\w*|"
    r"монтаж\w*|демонтаж\w*|сантехник\w*|электрик\w*|покос\w*|убрать снег|"
    r"разнорабоч\w*|подсобник\w*|строител\w*|сварщик\w*|маляр\w*|плотник\w*|"
    r"плиточник\w*|ремонт\w*|вывоз мусор\w*|вынос мусор\w*|перенос мебел\w*|"
    r"помощник\w* на мероприят\w*|работа на мероприят\w*|работа на объект\w*|"
    r"нужен мастер|ищу мастера|срочно на объект)\b", re.I
)
PERMANENT_CUES = re.compile(
    r"\b(постоянн\w*|на месяц|месяц работ\w*|стабильн\w* оплат\w*|собеседован\w*|в офисе|график 2\s*/\s*2|полная занятость|полный рабочий день|график 5\s*/\s*2|оформление в штат|в штат на постоянной основе|"
    r"долгосрочн\w* трудоустройств\w*)\b", re.I
)
MONEY_RE = re.compile(r"(?<!\w)(\d{1,3}(?:[ \u00a0]\d{3})+|\d{3,7})\s*(?:₽|руб(?:\.|лей|ля)?|р\.?|за\s*(?:смену|день|час))", re.I)
MONEY_CONTEXT_RE = re.compile(r"(?:оплат\w*|заплачу|плачу|ставка|бюджет|цена)\D{0,12}(\d{1,3}(?:[ \u00a0]\d{3})+|\d{3,7})", re.I)

def extract_money(text_value):
    raw = MONEY_RE.findall(text_value) + MONEY_CONTEXT_RE.findall(text_value)
    values = []
    for value in raw:
        try:
            amount = int(value.replace(" ", ""))
            if 100 <= amount <= 1000000:
                values.append(amount)
        except ValueError:
            pass
    return values


def detect_city(text_value):
    normalized = clean(text_value).lower().replace("ё", "е")
    cities = [
        ("Миасс", "миасс"), ("Копейск", "копейск"), ("Коркино", "коркино"),
        ("Златоуст", "златоуст"), ("Магнитогорск", "магнитогорск"),
        ("Чебаркуль", "чебаркуль"), ("Троицк", "троицк"),
        ("Южноуральск", "южноуральск"), ("Еманжелинск", "еманжелинск"),
        ("Снежинск", "снежинск"), ("Озерск", "озерск"), ("Кыштым", "кыштым"),
        ("Сатка", "сатка")
    ]
    for city, token in cities:
        if token in normalized:
            return city
    return "Челябинск"


def detect_area(text_value):
    normalized = clean(text_value).lower().replace("ё", "е")
    areas = [
        ("ЧТЗ", "чтз"), ("Чурилово", "чурилово"), ("Ленинский район", "ленинск"),
        ("Курчатовский район", "курчатовск"), ("Металлургический район", "металлург"),
        ("Центральный район", "центральн"), ("Советский район", "советск"),
        ("Калининский район", "калининск"), ("Парковый", "парков"),
        ("Северо-Запад", "северо запад")
    ]
    for area, token in areas:
        if token in normalized:
            return area
    return ""


def parse_telegram_channel(session, username):
    url = f"https://t.me/s/{username}"
    try:
        response = session.get(url, timeout=35)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
    except Exception as exc:
        print(f"Telegram @{username}: источник недоступен: {exc}")
        return []

    parsed = []
    for node in soup.select(".tgme_widget_message_wrap"):
        text_node = node.select_one(".tgme_widget_message_text")
        if not text_node:
            continue
        text_value = clean(text_node.get_text(" ", strip=True))
        if len(text_value) < 12:
            continue
        normalized = text_value.lower().replace("ё", "е")
        if not GIG_POST_CUES.search(normalized):
            continue
        if PERMANENT_CUES.search(normalized) and not re.search(r"разов\w*|на сегодня|на завтра|подработк\w*|шабашк\w*|халтур\w*", normalized):
            continue
        blocked = next((token for token in BLOCKED_TOKENS if token in normalized), None)
        if blocked:
            continue

        date_node = node.select_one("time[datetime]")
        published = date_node.get("datetime", "") if date_node else ""
        link_node = node.select_one("a.tgme_widget_message_date")
        post_url = link_node.get("href", "") if link_node else ""
        post_id = node.get("data-post", "") or post_url.rsplit("/", 1)[-1]
        if post_url.startswith("/"):
            post_url = "https://t.me" + post_url
        if not post_url and post_id:
            post_url = "https://t.me/" + post_id.replace("/", "/")

        money = extract_money(text_value)
        salary = f"{max(money):,} ₽".replace(",", " ") if money else "Оплата не указана"
        today_terms = ("сегодня", "срочно", "сейчас")
        tomorrow_terms = ("завтра", "на следующий день")
        date_hint = "Сегодня" if any(x in normalized for x in today_terms) else ("Завтра" if any(x in normalized for x in tomorrow_terms) else "Дата уточняется")
        if re.search(r"на один день|разов\w*|на сегодня|на завтра|шабашк\w*|халтур\w*", normalized):
            kind = "Разовое задание"
        elif re.search(r"смен\w*|выход на|выходить на", normalized):
            kind = "Смена"
        else:
            kind = "Подработка"

        parsed.append({
            "id": f"tg-{username}-{post_id}",
            "title": (text_value[:100] + ("…" if len(text_value) > 100 else "")),
            "employer": f"Telegram · @{username}",
            "salary": salary,
            "salary_from": min(money) if money else 0,
            "salary_to": max(money) if money else 0,
            "currency": "RUB",
            "schedule": kind,
            "employment": "Разовая / временная",
            "experience": "Не указано",
            "description": text_value[:3000],
            "url": post_url or f"https://t.me/{username}",
            "phone": "",
            "published": published,
            "city": detect_city(text_value),
            "area": detect_area(text_value),
            "daily_payment": bool(re.search(r"ежедневн\w*|сразу после|после смены|в конце смены|оплат\w* в день", normalized)),
            "flexible": True,
            "search_query": "публичный Telegram-канал",
            "source": f"Telegram @{username}",
            "job_category": kind,
            "kind": kind,
            "date_hint": date_hint,
            "is_gig": True
        })
    print(f"Telegram @{username}: найдено заданий {len(parsed)}")
    return parsed


def scan_telegram_gigs(session):
    all_posts = []
    for username in TELEGRAM_CHANNELS:
        all_posts.extend(parse_telegram_channel(session, username))
        time.sleep(1)
    return all_posts


def scan_vk_gigs(session):
    token = os.getenv("VK_ACCESS_TOKEN", "").strip()
    if not token:
        print("VK: пропуск — не задан секрет VK_ACCESS_TOKEN")
        return []
    found = []
    for domain in VK_COMMUNITIES:
        try:
            response = session.get(
                "https://api.vk.ru/method/wall.get",
                params={"domain": domain, "count": 100, "filter": "owner",
                        "access_token": token, "v": "5.199"},
                timeout=35
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("error"):
                print(f"VK {domain}: API error {payload['error']}")
                continue
            data = payload.get("response") or {}
            for post in data.get("items", []):
                text_value = clean(post.get("text", ""))
                normalized = text_value.lower().replace("ё", "е")
                if len(text_value) < 12 or not GIG_POST_CUES.search(normalized):
                    continue
                if PERMANENT_CUES.search(normalized) and not re.search(r"разов\w*|на сегодня|на завтра|подработк\w*|шабашк\w*|халтур\w*", normalized):
                    continue
                if any(token in normalized for token in BLOCKED_TOKENS):
                    continue
                owner_id = post.get("owner_id", "")
                post_id = post.get("id", "")
                money = extract_money(text_value)
                kind = "Разовое задание" if re.search(r"разов\w*|на сегодня|на завтра|шабашк\w*|халтур\w*|грузчик\w*|разгруз\w*|погруз\w*", normalized) else ("Смена" if re.search(r"смен\w*|выход на", normalized) else "Подработка")
                found.append({
                    "id": f"vk-{owner_id}-{post_id}", "title": text_value[:100],
                    "employer": f"ВКонтакте · {domain}",
                    "salary": f"{max(money):,} ₽".replace(",", " ") if money else "Оплата не указана",
                    "salary_from": min(money) if money else 0, "salary_to": max(money) if money else 0,
                    "currency": "RUB", "schedule": kind, "employment": "Разовая / временная",
                    "experience": "Не указано", "description": text_value[:3000],
                    "url": f"https://vk.com/wall{owner_id}_{post_id}", "phone": "",
                    "published": datetime.fromtimestamp(post.get("date", 0), timezone.utc).isoformat() if post.get("date") else "",
                    "city": detect_city(text_value),
            "area": detect_area(text_value), "daily_payment": bool(re.search(r"ежедневн\w*|сразу после|после смены|в конце смены|оплат\w* в день", normalized)),
                    "flexible": True, "search_query": "VK wall.get", "source": f"ВКонтакте · {domain}",
                    "job_category": kind, "kind": kind, "date_hint": "Сегодня" if "сегодня" in normalized else ("Завтра" if "завтра" in normalized else "Дата уточняется"),
                    "is_gig": True
                })
            print(f"VK {domain}: найдено заданий {len(found)}")
        except Exception as exc:
            print(f"VK {domain}: ошибка источника: {exc}")
        time.sleep(0.5)
    return found

def main():
    session = requests.Session()
    session.headers.update(HEADERS)
    vacancies = {}

    # Лента приложения предназначена только для краткосрочных заданий.
    # Официальный каталог вакансий отключён: он возвращает преимущественно штатные вакансии.
    telegram_gigs = scan_telegram_gigs(session)
    vk_gigs = scan_vk_gigs(session)
    seen_tasks = set()
    for gig in telegram_gigs + vk_gigs:
        task_text = clean(gig.get("description") or gig.get("title")).lower().replace("ё", "е")
        task_key = re.sub(r"\W+", " ", task_text).strip()
        if not task_key or task_key in seen_tasks:
            continue
        seen_tasks.add(task_key)
        vacancies[gig["id"]] = gig

    found = sorted(vacancies.values(), key=lambda x: x["published"], reverse=True)[:3000]
    if not found:
        print("Краткосрочных заданий пока не найдено; публикую пустую ленту, чтобы не показывать старые постоянные вакансии.")

    for path in ("jobs.json", "docs/jobs.json"):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(found, f, ensure_ascii=False, indent=2)

    old = set()
    if os.path.exists("previous_ids.txt"):
        with open("previous_ids.txt", encoding="utf-8") as f:
            old = set(f.read().splitlines())
    new = [x for x in found if x["id"] not in old]
    with open("previous_ids.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(x["id"] for x in found[:5000]))

    print(f"Telegram gigs: {len(telegram_gigs)}; VK gigs: {len(vk_gigs)}")
    print(f"Published {len(found)} unique short-term tasks, {len(new)} new")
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
