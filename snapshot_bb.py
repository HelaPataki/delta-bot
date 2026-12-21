"""
Голосования Snapshot за выкуп / сжигание токенов / включение комиссий (fee switch) и цена токена (идея 21.12.2026).
ДАННЫЕ: hub.snapshot.org/graphql — закрытые предложения 2021–2026 с этими словами в заголовке; токен — symbol
  пространства (space) Snapshot; берём только те, у кого есть USDT-перп Binance. «Прошло» — первый вариант
  (обычно «For/Yes») набрал больше всех голосов.
ВХОД: открытие первого часа после окончания голосования (результат уже известен) — лонг; держим 1 / 3 / 7 / 14 дней,
  стоп 15%; комиссия 0,1%. Отдельно — ход за 7 дней ДО конца голосования (успели ли «отыграть» заранее) и BTC.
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

OUT = "results/snapshot_bb"
URL = "https://hub.snapshot.org/graphql"
WORDS = ["buyback", "buy back", "buy-back", "burn", "fee switch", "repurchase", "revenue share", "staking rewards from fees"]
PAT = re.compile(r"buy.?back|burn|fee switch|repurchase|revenue.?shar", re.I)


def q(query, var):
    for i in range(5):
        try:
            r = requests.post(URL, json={"query": query, "variables": var}, timeout=60)
            if r.status_code == 200 and "data" in r.json():
                return r.json()["data"]
            print("snapshot", r.status_code, r.text[:200])
        except Exception as e:  # noqa: BLE001
            print("snapshot", e)
        time.sleep(5 * (i + 1))
    return None


QUERY = """query($w:String!,$skip:Int!){proposals(first:1000,skip:$skip,where:{title_contains:$w,state:"closed"},orderBy:"end",orderDirection:desc){
 id title start end choices scores scores_total votes space{id name symbol}}}"""


def fetch():
    rows = {}
    for w in WORDS:
        skip = 0
        while skip <= 5000:
            d = q(QUERY, {"w": w, "skip": skip})
            ps = (d or {}).get("proposals") or []
            for p in ps:
                rows[p["id"]] = p
            print(w, skip, len(ps), flush=True)
            if len(ps) < 1000:
                break
            skip += 1000
            time.sleep(1)
    return list(rows.values())


def trade(k, i, n, stop=15):
    en = k.o[i]; j = min(len(k) - 1, i + n * 24 - 1)
    hit = np.nonzero(k.l[i:j + 1] <= en * (1 - stop / 100))[0]
    return (-stop if len(hit) else (k.c[j] / en - 1) * 100) - 0.1


def main():
    os.makedirs(OUT, exist_ok=True)
    P = fetch()
    print("предложений", len(P))
    perps = set(Hst.list_symbols())
    ev = []
    for p in P:
        if not PAT.search(p["title"] or ""):
            continue
        s = ((p.get("space") or {}).get("symbol") or "").upper().strip()
        sym = next((pre + s + "USDT" for pre in ("", "1000") if pre + s + "USDT" in perps), None)
        if not sym or s in ("ETH", "BTC", "USDT", "VOTE", "POINTS"):
            continue
        sc = p.get("scores") or []
        passed = bool(sc) and int(np.argmax(sc)) == 0 and (p.get("scores_total") or 0) > 0
        ev.append({"perp": sym, "space": p["space"]["id"], "title": p["title"][:90], "end": int(p["end"]) * 1000,
                   "прошло": passed, "голосов": p.get("votes"), "тип": "сжигание" if re.search("burn", p["title"], re.I) else "выкуп/комиссии"})
    E = pd.DataFrame(ev).sort_values("end")
    E = E[E.end < pd.Timestamp("2026-12-06", tz="UTC").timestamp() * 1000]
    print("с перпом Binance", len(E))
    btc = {}
    def load(e):
        t = pd.Timestamp(e["end"], unit="ms")
        return LT.hours(e["perp"], t - pd.Timedelta(days=9), t + pd.Timedelta(days=16))
    recs = E.to_dict("records")
    with ThreadPoolExecutor(12) as ex:
        ks = list(ex.map(load, recs))
    R = []
    for e, k in zip(recs, ks):
        if k is None:
            continue
        i = int(np.searchsorted(k.t.to_numpy(), e["end"], side="right"))
        if i < 168 or i + 14 * 24 > len(k):
            continue
        r = dict(e, год=pd.Timestamp(e["end"], unit="ms").year, **{"7д до %": (k.o[i] / k.o[i - 168] - 1) * 100})
        for n in (1, 3, 7, 14):
            r[f"ход {n}д"] = (k.c[i + n * 24 - 1] / k.o[i] - 1) * 100
            r[f"лонг {n}д с15"] = trade(k, i, n)
        R.append(r)
    R = pd.DataFrame(R)
    R.to_csv(f"{OUT}/events.csv", index=False)
    cols = ["7д до %", "ход 1д", "ход 3д", "ход 7д", "ход 14д", "лонг 3д с15", "лонг 7д с15", "лонг 14д с15"]
    L = ["# Голосования за выкуп / сжигание (Snapshot)", "", __doc__.strip(), "",
         f"Предложений со словами: {len(P)}; с перпом Binance: {len(E)}; с ценой: {len(R)}", ""]
    R["все"] = "все"
    for g in (["все"], ["прошло"], ["тип", "прошло"], ["год", "прошло"]):
        t = R.groupby(g)[cols].mean().round(2); t["n"] = R.groupby(g).size()
        t["лонг 7д в плюсе %"] = R.groupby(g)["лонг 7д с15"].apply(lambda x: (x > 0).mean() * 100).round(0)
        L += [f"## По {' × '.join(g)}", "", t.to_markdown(), ""]
    L += ["## Все события", "", R[["end", "perp", "title", "прошло", "7д до %", "ход 7д"]].assign(end=lambda d: pd.to_datetime(d.end, unit="ms").dt.date).round(1).to_markdown(index=False)]
    open(f"{OUT}/summary.md", "w").write("\n".join(L))
    print("\n".join(L[:40]))


if __name__ == "__main__":
    main()
