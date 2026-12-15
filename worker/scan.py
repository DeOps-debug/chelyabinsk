import json, os, re, subprocess, time
import requests

API = "https://api.hh.ru/vacancies"
HEADERS = {"User-Agent": "ChelyabinskJobsBot/1.0 (vacancy alerts)"}
TERMS = ["ежедневная оплата", "оплата ежедневно", "ежедневно", "свободный график", "гибкий график", "подработка"]
def clean(s): return re.sub(r"<[^>]+>", " ", s or "").strip()
def main():
    found, seen = [], set()
    for page in range(3):
        params={"area":104,"per_page":50,"page":page,"order_by":"publication_time","text":"(ежедневная оплата OR оплата ежедневно OR ежедневная OR свободный график OR гибкий график OR подработка)"}
        try:
            data=requests.get(API,params=params,headers=HEADERS,timeout=25).json()
        except Exception as e:
            print("HH API error:",e); continue
        for v in data.get("items",[]):
            vid=str(v.get("id"))
            if vid in seen: continue
            seen.add(vid)
            employer=(v.get("employer") or {}).get("name","Работодатель")
            title=clean(v.get("name"))
            snippet=clean((v.get("snippet") or {}).get("requirement","")+" "+(v.get("snippet") or {}).get("responsibility","")).lower()
            schedule=(v.get("schedule") or {}).get("name","")
            payment_text=(title+" "+snippet+" "+schedule).lower()
            if not any(t in payment_text for t in TERMS): continue
            sal=v.get("salary") or {}
            salary="Зарплата не указана"
            if sal:
                lo=sal.get("from"); hi=sal.get("to"); cur=sal.get("currency","RUR")
                salary=f'{lo or ""}–{hi or ""} {cur}'.strip("– ")
            phone=""
            contacts=v.get("contacts") or {}
            for c in contacts.get("phones",[]) or []:
                if c.get("number"): phone=c["number"]; break
            found.append({"id":vid,"title":title,"employer":employer,"salary":salary,"schedule":schedule,"url":v.get("alternate_url",""),"phone":phone,"published":v.get("published_at","")})
    found.sort(key=lambda x:x["published"],reverse=True)
    with open("jobs.json","w",encoding="utf-8") as f: json.dump(found[:150],f,ensure_ascii=False,indent=2)
    old=set()
    if os.path.exists("previous_ids.txt"):
        old=set(open("previous_ids.txt",encoding="utf-8").read().splitlines())
    new=[x for x in found if x["id"] not in old]
    open("previous_ids.txt","w",encoding="utf-8").write("\n".join(x["id"] for x in found[:500]))
    if new and os.getenv("FCM_SERVICE_ACCOUNT"):
        send_push(new[:5])
    print(f"Found {len(found)} matching vacancies, {len(new)} new")
def send_push(items):
    import google.auth
    from google.auth.transport.requests import Request
    creds_info=json.loads(os.environ["FCM_SERVICE_ACCOUNT"])
    from google.oauth2 import service_account
    creds=service_account.Credentials.from_service_account_info(creds_info,scopes=["https://www.googleapis.com/auth/firebase.messaging"])
    creds.refresh(Request())
    project=creds_info["project_id"]
    for v in items:
        payload={"message":{"topic":"chelyabinsk-jobs","notification":{"title":"Новая вакансия: "+v["title"][:90],"body":(v["employer"]+" • "+v["salary"])[:160]},"data":{"url":v["url"]}}}
        r=requests.post(f"https://fcm.googleapis.com/v1/projects/{project}/messages:send",headers={"Authorization":"Bearer "+creds.token,"Content-Type":"application/json"},json=payload,timeout=20)
        print("FCM",r.status_code,r.text[:200])
if __name__=="__main__": main()
