"""Тег «Monitoring» на Binance (идея 15.12.2026): шорт монет, которым Binance повесил тег мониторинга.

МЕХАНИКА: Binance периодически помечает слабые монеты тегом Monitoring («кандидаты на делистинг»). Часть держателей
  выходит, часть монет потом делистят. Похоже на наш делистинг-шорт, но событие раньше.
ДАННЫЕ: лента объявлений Binance (bapi cms): все статьи разделов Delisting (161) и Latest News (49) — сохраняем
  в results/monitoring_tag/announcements.csv.gz (пригодится для спот-листингов и аирдропов). Берём статьи с
  «Monitoring Tag» в заголовке, из текста — тикеры, у которых есть USDT-перпетуал. Тип: добавили тег / сняли тег.
СДЕЛКА: шорт фьючерса (для «сняли тег» — лонг) с открытия часа через 1 ч / 4 ч / 24 ч после объявления,
  выход через 1 / 3 / 7 / 14 / 30 дней, комиссия 0,1%, фандинг НЕ учтён (у умирающих монет он часто против шорта).
  Плюс стопы 15% и 30% на горизонте 14 дней, худший ход против. По годам.
Живых ботов не трогает.
"""
import json
import os
import re
import time

import numpy as np
import pandas as pd
import requests

os.environ.setdefault("START", "2023-01-01")
import history as Hst  # noqa: E402

OUT = os.environ.get("OUT", "results/monitoring_tag")
API = "https://www.binance.com/bapi/composite/v1/public/cms/article"
HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
CATS = tuple(int(x) for x in os.environ.get("CATS", "161,49,48,93").split(","))
H = 3600_000
FEE = 0.1


def get(url, **p):
    for i in range(5):
        try:
            r = requests.get(url, params=p, headers=HDR, timeout=30)
            if r.status_code == 200:
                return r.json()
        except Exception as e:  # noqa: BLE001
            print("get", e)
        time.sleep(2 + 3 * i)
    return None


def all_articles():
    rows = []
    for cat in CATS:
        page = 1
        while True:
            j = get(f"{API}/list/query", type=1, pageNo=page, pageSize=50, catalogId=cat)
            cs = (j or {}).get("data", {}).get("catalogs") or []
            arts = cs[0].get("articles") if cs else None
            total = cs[0].get("total", 0) if cs else 0
            seen = {r["id"] for r in rows}
            if not arts or all(a["id"] in seen for a in arts) or page > 200:
                break
            for a in arts:
                rows.append({"cat": cat, "id": a["id"], "code": a["code"], "title": a["title"], "t": a["releaseDate"]})
            print(cat, page, len(rows), flush=True)
            page += 1
            if (page - 1) * 50 >= total:
                break
            time.sleep(0.4)
    d = pd.DataFrame(rows).drop_duplicates("id")
    d["дата (UTC)"] = pd.to_datetime(d.t, unit="ms").dt.strftime("%Y-%m-%d %H:%M")
    return d


def body_text(code):
    j = get(f"{API}/detail/query", articleCode=code)
    b = (j or {}).get("data", {}).get("body") or ""
    txt = []

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("text"), str):
                txt.append(x["text"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    try:
        walk(json.loads(b))
    except Exception:  # noqa: BLE001
        txt.append(re.sub(r"<[^>]+>", " ", b))
    return " ".join(txt)


def main():
    os.makedirs(OUT, exist_ok=True)
    if os.path.exists(f"{OUT}/announcements.csv.gz"):
        arts = pd.read_csv(f"{OUT}/announcements.csv.gz")
    else:
        arts = all_articles()
        arts.to_csv(f"{OUT}/announcements.csv.gz", index=False)
    mon = arts[arts.title.str.contains("monitoring tag", case=False)].sort_values("t")
    print("статей про Monitoring Tag:", len(mon))
    perps = {s[:-4] for s in Hst.list_symbols() if s.endswith("USDT")}
    ev = []
    def coins_of(part):
        return sorted({c for c in re.findall(r"\b[A-Z0-9]{2,12}\b", part) if c in perps})
    for a in mon.itertuples():
        t = re.sub(r" on 20\d\d-\d\d-\d\d.*$", "", a.title)
        # разбиваем заголовок на части: «Include …» (добавили Monitoring), «Remove the Monitoring Tag for …»
        # (сняли Monitoring), «Remove the Seed Tag for …» (сняли Seed — другое событие, отдельно)
        parts = re.split(r"(?i),?\s*(?:and\s+)?(?=remove the )|\s+and (?=the seed tag)", t)
        for p_ in parts:
            if re.match(r"(?i)remove the monitoring tag", p_):
                kind = "сняли"
            elif re.match(r"(?i)(remove )?the seed tag", p_):
                kind = "сняли Seed"
            else:
                kind = "добавили"
                p_ = re.split(r"(?i)include|tag to", p_)[-1]
            for c in coins_of(p_):
                ev.append({"монета": c + "USDT", "тип": kind, "t": a.t, "дата (UTC)": a._6, "статья": a.title})
    ev = pd.DataFrame(ev)
    ev.to_csv(f"{OUT}/monitoring_events.csv", index=False)
    print("событий:", len(ev), ev["тип"].value_counts().to_dict() if len(ev) else "")
    rows = []
    for e in ev.itertuples():
        try:
            k = Hst.load_klines(e.монета, "1h")
        except Exception as ex:  # noqa: BLE001
            print(e.монета, ex)
            continue
        if k is None or k.empty:
            continue
        k = k.set_index("open_time")
        h0 = e.t // H * H
        side = -1 if e.тип == "добавили" else 1   # снятие тега — лонг
        r = {"монета": e.монета, "тип": e.тип, "дата (UTC)": e._4, "год": int(e._4[:4])}
        for lag in (1, 4, 24):
            te = h0 + lag * H
            if te not in k.index:
                continue
            p0 = k.open[te]
            seg = k.loc[te:]
            for days in (1, 3, 7, 14, 30):
                tx = te + days * 24 * H
                if tx in k.index:
                    r[f"вход +{lag}ч, {days}д %"] = round(side * (k.open[tx] / p0 - 1) * 100 - FEE, 2)
            w = seg.loc[:te + 14 * 24 * H]
            if len(w) >= 14 * 24 * 0.9:
                adv = (w.high.max() / p0 - 1) * 100 if side < 0 else (1 - w.low.min() / p0) * 100
                r[f"вход +{lag}ч, худший ход против 14д %"] = round(adv, 1)
                for st in (15, 30):
                    hit = adv >= st
                    r[f"вход +{lag}ч, стоп {st}% 14д %"] = (-st - FEE) if hit else r.get(f"вход +{lag}ч, 14д %")
        # ход от объявления до входа (сколько уже упало за первый час)
        if h0 in k.index and h0 + H in k.index:
            r["ход в первый час %"] = round((k.open[h0 + H] / k.open[h0] - 1) * 100, 2)
        rows.append(r)
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/monitoring_trades.csv", index=False)
    md = [__doc__, f"\nСтатей про тег: {len(mon)}; событий (монета × статья) с фьючерсом: {len(ev)}; с ценами: {len(d)}.\n"]
    for kind, g in d.groupby("тип"):
        md.append(f"\n## Тег {kind} ({len(g)}) — {'шорт' if kind == 'добавили' else 'лонг'}; по годам {g.groupby('год').size().to_dict()}\n")
        cols = [c for c in d.columns if c.startswith("вход")]
        tab = []
        for c in cols:
            row = {"вариант": c}
            for p, gp in list(g.groupby("год")) + [("все", g)]:
                x = gp[c].dropna()
                row[str(p)] = (f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—") \
                    if "худший" not in c else (f"{x.mean():.0f} / {x.median():.0f} (макс {x.max():.0f})" if len(x) else "—")
            tab.append(row)
        md.append("Ячейки: среднее / медиана (доля в плюсе, сделок).\n")
        md.append(pd.DataFrame(tab).to_markdown(index=False))
        if "ход в первый час %" in g:
            md.append(f"\nХод в первый час после объявления: среднее {g['ход в первый час %'].mean():+.2f}%, медиана {g['ход в первый час %'].median():+.2f}%")
    open(f"{OUT}/monitoring_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:6000])


if __name__ == "__main__":
    main()
