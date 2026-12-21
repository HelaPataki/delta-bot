"""
Миграции, обмены и переименования токенов (идея 21.12.2026).
ДАННЫЕ: анонсы Binance (results/levtier/migr.json, собраны с сервера levtier_fetch.py): заголовки со словами
  swap / rebrand / migration / redenomination / rename / ticker change / token split / contract address.
МОНЕТА: первый тикер в скобках в заголовке; берём только те, у кого в момент анонса торговался USDT-перп Binance.
ТИП: «ребрендинг» (rebrand / rename / ticker), «деноминация» (redenomination / split), «миграция» (swap / migration / contract).
ВХОД: открытие первого часа после публикации. Ход за 24 ч до анонса; после: 1 / 3 / 7 / 14 дней;
  лонг и шорт со стопом 20%, комиссия 0,1%; BTC за то же время.
"""
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import levtier as LT

OUT = "results/migr"


def main():
    os.makedirs(OUT, exist_ok=True)
    A = json.load(open("results/levtier/migr.json"))
    perps = set(Hst.list_symbols())
    ev = []
    for a in A:
        t = a["title"]
        if re.search(r"earn|launchpool|simple|loan|margin|convert|staking|futures will|wallet|alpha|delist", t, re.I) and not re.search(r"rebrand|swap", t, re.I):
            continue
        tk = re.findall(r"\(([A-Z0-9]{2,12})\)", t)
        if not tk:
            continue
        s = next((pre + tk[0] + "USDT" for pre in ("", "1000") if pre + tk[0] + "USDT" in perps), None)
        if not s:
            continue
        typ = "ребрендинг" if re.search(r"rebrand|renam|ticker", t, re.I) else ("деноминация" if re.search(r"redenom|split", t, re.I) else "миграция")
        ev.append({"symbol": s, "pub": int(a["ts"]), "тип": typ, "title": t[:110]})
    E = pd.DataFrame(ev).drop_duplicates(["symbol"]).sort_values("pub")
    print("событий", len(E), E["тип"].value_counts().to_dict())

    def load(e):
        t = pd.Timestamp(e["pub"], unit="ms")
        return LT.hours(e["symbol"], t - pd.Timedelta(days=3), t + pd.Timedelta(days=16))
    recs = E.to_dict("records")
    with ThreadPoolExecutor(12) as ex:
        ks = list(ex.map(load, recs))
    R = []
    for e, k in zip(recs, ks):
        if k is None:
            continue
        i = int(np.searchsorted(k.t.to_numpy(), e["pub"], side="right"))
        if i < 24 or i >= len(k) or k.t[i] - e["pub"] > 3 * 3600_000:
            continue
        en = k.o[i]
        r = dict(e, год=pd.Timestamp(e["pub"], unit="ms").year, **{"24ч до %": (en / k.o[i - 24] - 1) * 100,
                 "контракт жил после, дней": (k.t.iloc[-1] - k.t[i]) / 86400_000})
        for name, h in (("1д", 24), ("3д", 72), ("7д", 168), ("14д", 336)):
            j = min(len(k) - 1, i + h - 1)
            r[f"ход {name}"] = (k.c[j] / en - 1) * 100
            up = np.nonzero(k.h[i:j + 1] >= en * 1.2)[0]; dn = np.nonzero(k.l[i:j + 1] <= en * 0.8)[0]
            r[f"лонг {name}"] = (-20 if len(dn) else r[f"ход {name}"]) - 0.1
            r[f"шорт {name}"] = (-20 if len(up) else -r[f"ход {name}"]) - 0.1
        R.append(r)
    R = pd.DataFrame(R)
    R.to_csv(f"{OUT}/events.csv", index=False)
    cols = ["24ч до %", "ход 1д", "ход 3д", "ход 7д", "ход 14д", "лонг 3д", "лонг 7д", "шорт 3д", "шорт 7д", "шорт 14д"]
    L = ["# Миграции и переименования", "", __doc__.strip(), "", f"Анонсов со словами: {len(A)}; событий с перпом и ценой: {len(R)}", ""]
    R["все"] = "все"
    for g in (["все"], ["тип"], ["год"]):
        t = R.groupby(g)[cols].mean().round(2); t["n"] = R.groupby(g).size()
        t["шорт 7д >0 %"] = R.groupby(g)["шорт 7д"].apply(lambda x: (x > 0).mean() * 100).round(0)
        L += [f"## По {' × '.join(g)}", "", t.to_markdown(), ""]
    L += ["## Все события", "", R[["symbol", "тип", "title", "24ч до %", "ход 1д", "ход 7д", "ход 14д"]].round(1).to_markdown(index=False)]
    open(f"{OUT}/summary.md", "w").write("\n".join(L))
    print("\n".join(L[:25]))


if __name__ == "__main__":
    main()
