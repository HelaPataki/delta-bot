"""Сбор анонсов Binance об изменении плеча и маржинальных уровней фьючерсов (идея 21.12.2026).
Источник: CMS Binance (список статей по каталогам) — запускать с сервера (Токио), из США Binance закрыт."""
import json, os, re, sys, time
import requests

CMS = "https://www.binance.com/bapi/composite/v1/public/cms/article"
OUT = "results/levtier"
H = {"User-Agent": "Mozilla/5.0", "lang": "en"}
PAT = re.compile(os.environ.get("PAT", r"leverage|margin tier"), re.I)
NAME = os.environ.get("NAME", "announcements")
CATS = tuple(int(x) for x in os.environ.get("CATS", "49,161,50,51,93,157,128").split(","))


def get(path, **p):
    for i in range(4):
        try:
            r = requests.get(f"{CMS}/{path}", params=p, headers=H, timeout=20)
            if r.status_code == 200:
                return r.json().get("data")
            print(path, p, r.status_code, file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print(path, e, file=sys.stderr)
        time.sleep(3 * (i + 1))
    return None


def main():
    os.makedirs(OUT, exist_ok=True)
    rows = []
    for cat in CATS:
        n = 0
        for page in range(1, 400):
            d = get("list/query", type=1, pageNo=page, pageSize=50, catalogId=cat)
            arts = ((d or {}).get("catalogs") or [{}])[0].get("articles") or []
            if not arts:
                break
            for a in arts:
                n += 1
                if PAT.search(a.get("title", "")):
                    rows.append({"cat": cat, "code": a["code"], "title": a["title"], "ts": a.get("releaseDate")})
            time.sleep(0.4)
        print("каталог", cat, "статей", n, "нашли всего", len(rows), flush=True)
    seen = set(); uniq = [r for r in rows if not (r["code"] in seen or seen.add(r["code"]))]
    for r in uniq:
        if True:
            d = get("detail/query", articleCode=r["code"]) or {}
            body = d.get("body") or d.get("content") or ""
            r["body"] = re.sub(r"<[^>]+>", " ", body if isinstance(body, str) else json.dumps(body, ensure_ascii=False))[:20000]
            time.sleep(0.5)
    json.dump(uniq, open(f"{OUT}/{NAME}.json", "w"), ensure_ascii=False)
    print("уникальных", len(uniq), "с текстом", sum(1 for r in uniq if r.get("body")))


if __name__ == "__main__":
    main()
