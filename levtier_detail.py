"""Полные тексты и таблицы анонсов плеча (дополнение к levtier_fetch.py). Запуск с сервера."""
import json, re, time
import requests
import levtier_fetch as F


def walk(n, out, tables):
    if isinstance(n, list):
        for x in n:
            walk(x, out, tables)
        return
    if not isinstance(n, dict):
        return
    if n.get("node") == "text":
        out.append(n.get("text", ""))
    tag = n.get("tag")
    if tag == "table":
        tables.append([])
    if tag == "tr" and tables:
        tables[-1].append([])
    if tag in ("td", "th") and tables and tables[-1]:
        o = []
        walk(n.get("child", []), o, tables)
        tables[-1][-1].append(re.sub(r"\s+", " ", " ".join(o)).strip())
        out.append(" ".join(o))
        return
    walk(n.get("child", []), out, tables)


A = json.load(open(f"{F.OUT}/announcements.json"))
res = []
for a in A:
    if not re.search(r"futures|usd.?s?-?m|perpetual", a["title"], re.I):
        continue
    d = F.get("detail/query", articleCode=a["code"]) or {}
    body = d.get("body") or ""
    out, T = [], []
    try:
        walk(json.loads(body), out, T)
    except Exception:  # noqa: BLE001
        out = [re.sub(r"<[^>]+>", " ", body)]
    res.append({"code": a["code"], "title": a["title"], "ts": a["ts"], "text": re.sub(r"\s+", " ", " ".join(out)), "tables": T})
    time.sleep(0.4)
json.dump(res, open(f"{F.OUT}/details.json", "w"), ensure_ascii=False)
print("готово", len(res), "с таблицами", sum(1 for r in res if r["tables"]))
