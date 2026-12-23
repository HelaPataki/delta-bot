"""Читает ли сервер ленту объявлений Upbit и как быстро. Только чтение."""
import requests, time, json
for u in ("https://api-manager.upbit.com/api/v1/announcements?os=web&page=1&per_page=20&category=trade", "https://api-manager.upbit.com/api/v1/announcements?os=web&page=1&per_page=20&category=all"):
    for i in range(3):
        t = time.time()
        try: r = requests.get(u, timeout=15, headers={"Accept": "application/json", "Accept-Language": "ko-KR"})
        except Exception as e: print(repr(e)[:200]); break  # noqa: BLE001
        print(r.status_code, round(time.time() - t, 2), "с", r.headers.get("server"), r.headers.get("cf-cache-status"), r.headers.get("age"), r.headers.get("cache-control"), len(r.text))
        if r.status_code != 200: print(r.text[:200]); break
        time.sleep(1)
    if r.status_code == 200:
        d = r.json()["data"]; print({k: v for k, v in d.items() if k != "notices"}); [print(n.get("listed_at"), n.get("first_listed_at"), n.get("title")) for n in d["notices"]]
