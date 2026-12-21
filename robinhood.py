"""
Листинги на Robinhood и цена монеты на фьючерсах Binance (идея 21.12.2026).
СОБЫТИЯ: заголовки новостей из GDELT (открытая база мировых новостей) 2023-07…2026-12 по запросу
  «Robinhood (lists / adds / listing)»; из заголовка достаём монету (тикер в скобках/с $, или название по CoinGecko),
  оставляем те, у кого есть USDT-перп Binance. Время события — первое появление новости в GDELT (час).
  Повторы по монете в пределах 30 дней — одно событие. Слухи («rumor», «could», «may») — отдельно.
ДАЛЕЕ (1h-свечи): ход за 24 ч до новости; лонг и шорт с открытия следующего часа: 1 ч, 4 ч, 1 / 3 / 7 дней,
  стоп 15%, комиссия 0,1%. BTC за то же время — контроль. Мало событий — смотреть каждый случай глазами.
"""
import datetime as dt
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests

import history as Hst
import levtier as LT

OUT = "results/robinhood"
G = "https://api.gdeltproject.org/api/v2/doc/doc"
STOP = {"THE", "AND", "FOR", "NEW", "NOW", "ITS", "APP", "USD", "ETF", "CEO", "SEC", "LISTS", "ADDS", "LIST", "COIN", "TOKEN",
        "CRYPTO", "US", "EU", "UK", "HOOD", "ROBINHOOD", "WITH", "AFTER", "AS", "TO", "ON", "IN", "OF", "A", "BITCOIN", "ETHEREUM",
        "SUPPORT", "TRADING", "MORE", "TOKENS", "COINS", "FIVE", "TWO", "THREE", "FOUR", "STOCK", "STOCKS", "MEME"}


def gdelt(a, b):
    for i in range(4):
        try:
            r = requests.get(G, params={"query": 'robinhood (lists OR adds OR listing OR "now available")', "mode": "artlist", "format": "json",
                                        "maxrecords": 250, "startdatetime": a, "enddatetime": b, "sourcelang": "english"},
                             headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
            if r.status_code == 200 and r.text.strip().startswith("{"):
                return r.json().get("articles", [])
            print("gdelt", r.status_code, r.text[:100])
        except Exception as e:  # noqa: BLE001
            print("gdelt", e)
        time.sleep(20 * (i + 1))
    return []


def fetch():
    os.makedirs(OUT, exist_ok=True)
    arts = []
    for w0 in pd.date_range("2023-07-01", "2026-12-20", freq="30D"):
        w1 = w0 + pd.Timedelta(days=30)
        arts += gdelt(w0.strftime("%Y%m%d%H%M%S"), w1.strftime("%Y%m%d%H%M%S"))
        print(w0.date(), len(arts), flush=True)
        time.sleep(12)
    A = pd.DataFrame(arts).drop_duplicates("url")
    A.to_csv(f"{OUT}/gdelt_articles.csv.gz", index=False)
    print("статей", len(A))


def main():
    A = pd.read_csv(f"{OUT}/gdelt_articles.csv.gz")
    perps = set(Hst.list_symbols())
    cl = requests.get("https://api.coingecko.com/api/v3/coins/list", timeout=60).json()
    caps = Hst.coingecko_mcaps(pages=6)
    name2sym = {}
    for c in cl:
        s = c["symbol"].upper(); n = c["name"].lower()
        if f"{s}USDT" in perps and len(n) >= 4 and caps.get(s, 0) > 0:
            if n not in name2sym or caps.get(s, 0) > caps.get(name2sym[n], 0):
                name2sym[n] = s
    rows = []
    for a in A.to_dict("records"):
        t = str(a.get("title") or "")
        if not re.search(r"robinhood", t, re.I) or not re.search(r"\b(list|lists|listed|listing|adds|added|now available|launches trading)\b", t, re.I):
            continue
        found = set(re.findall(r"\(\$?([A-Z0-9]{2,10})\)", t)) | set(re.findall(r"\$([A-Z][A-Z0-9]{1,9})\b", t))
        low = t.lower()
        for n, s in name2sym.items():
            if re.search(rf"\b{re.escape(n)}\b", low):
                found.add(s)
        for s in found:
            if s in STOP or f"{s}USDT" not in perps or s in ("BTC", "ETH"):
                continue
            rows.append({"symbol": f"{s}USDT", "seen": pd.to_datetime(a["seendate"], format="%Y%m%dT%H%M%SZ", utc=True),
                         "title": t[:140], "слух": bool(re.search(r"rumou?r|could|may |might|eyes|speculat|roadmap", t, re.I))})
    E = pd.DataFrame(rows).sort_values("seen")
    ev = []
    for s, g in E.groupby("symbol"):
        last = None
        for r in g.to_dict("records"):
            if last is None or (r["seen"] - last).days > 30:
                ev.append(r); last = r["seen"]
    E = pd.DataFrame(ev).sort_values("seen")
    print("событий", len(E))

    def load(e):
        return LT.hours(e["symbol"], e["seen"].tz_localize(None) - pd.Timedelta(days=3), e["seen"].tz_localize(None) + pd.Timedelta(days=9))
    recs = E.to_dict("records")
    with ThreadPoolExecutor(12) as ex:
        ks = list(ex.map(load, recs))
    R = []
    for e, k in zip(recs, ks):
        if k is None:
            continue
        ms = e["seen"].timestamp() * 1000
        i = int(np.searchsorted(k.t.to_numpy(), ms, side="right"))
        if i < 24 or i + 168 > len(k):
            continue
        en = k.o[i]
        r = dict(e, год=e["seen"].year, **{"24ч до %": (en / k.o[i - 24] - 1) * 100})
        for name, h in (("1ч", 1), ("4ч", 4), ("1д", 24), ("3д", 72), ("7д", 168)):
            j = i + h - 1
            r[f"ход {name}"] = (k.c[j] / en - 1) * 100
            up = np.nonzero(k.h[i:j + 1] >= en * 1.15)[0]; dn = np.nonzero(k.l[i:j + 1] <= en * 0.85)[0]
            r[f"лонг {name}"] = (-15 if len(dn) else r[f"ход {name}"]) - 0.1
            r[f"шорт {name}"] = (-15 if len(up) else -r[f"ход {name}"]) - 0.1
        R.append(r)
    R = pd.DataFrame(R)
    R.to_csv(f"{OUT}/events.csv", index=False)
    cols = ["24ч до %", "ход 1ч", "ход 4ч", "ход 1д", "ход 3д", "ход 7д", "лонг 4ч", "лонг 1д", "шорт 1д", "шорт 3д", "шорт 7д"]
    L = ["# Листинги Robinhood", "", __doc__.strip(), "", f"Статей GDELT: {len(A)}; событий с ценой: {len(R)}", ""]
    R["все"] = "все"
    for g in (["все"], ["слух"], ["год"]):
        t = R.groupby(g)[cols].mean().round(2); t["n"] = R.groupby(g).size()
        L += [f"## По {' × '.join(g)}", "", t.to_markdown(), ""]
    L += ["## Все события", "", R[["seen", "symbol", "title", "24ч до %", "ход 4ч", "ход 1д", "ход 7д"]].round(1).to_markdown(index=False)]
    open(f"{OUT}/summary.md", "w").write("\n".join(L))
    print("\n".join(L[:30]))


if __name__ == "__main__":
    {"fetch": fetch, "analyze": main}[os.environ.get("MODE", "analyze")]()
