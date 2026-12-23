"""Был ли клифф разблокировки виден на DefiLlama ДО входа (снимок web.archive не позже входа)? 23.12.2026."""
import gzip, json, calendar, time
import numpy as np, pandas as pd
R = json.load(gzip.open("results/audit23/unlock_pages.json.gz")); S = []
for k, v in R.items():
    if "defillama.com/unlocks" not in k: continue
    now = calendar.timegm(time.strptime(k[:14], "%Y%m%d%H%M%S")); d = {}
    for p in v["props"]["pageProps"].get("data") or []:
        sy = set()
        tp = p.get("tokenPrice")
        for q in (tp if isinstance(tp, list) else list((tp or {}).get("coins", {}).values()) if isinstance(tp, dict) else []):
            if isinstance(q, dict) and q.get("symbol"): sy.add(q["symbol"].upper())
        if p.get("tSymbol"): sy.add(p["tSymbol"].upper())
        ev = [(e["timestamp"], e.get("unlockType"), e.get("category"), sum(x for x in (e.get("noOfTokens") or []) if isinstance(x, (int, float)))) for e in (p.get("events") or [])]
        for s in sy: d.setdefault(s, []).append((ev, p.get("circSupply") or np.nan))
    S.append((now, d))
S.sort(key=lambda x: x[0]); print("снимков", len(S))
T = pd.read_csv("results/cycle_trades/trades.csv.gz"); u = T[(T["стратегия"] == "разблокировка") & (T["время"] == "00 UTC") & (T["тейк"] == 10)].copy(); out = []
for r in u.itertuples():
    t = r.t / 1000; T0 = t + 5 * 86400; b = r.symbol[:-4].replace("1000", ""); pr = [x for x in S if x[0] <= t]
    if not pr or T0 - pr[-1][0] > 69 * 86400: out.append(("нет снимка", np.nan, np.nan)); continue
    now, d = pr[-1]; age = (t - now) / 86400
    if b not in d: out.append(("монеты не было на сайте", age, np.nan)); continue
    ev = [e for x in d[b] for e in x[0]]; near = [e for e in ev if abs(e[0] - T0 - 43200) <= 1.6 * 86400 and e[1] != "linear"]
    w = [e for e in ev if e[1] != "linear"]
    out.append(("дата совпала" if near else "дата другая/нет события", age, min([(e[0] - T0) / 86400 for e in w], key=abs) if w else np.nan))
u[["вид", "возраст снимка", "сдвиг"]] = out; u["y"] = pd.to_datetime(u.t, unit="ms").dt.year
f = lambda k, d=u: d.groupby(k).r.agg(["size", "mean", lambda x: x.std() / max(1, len(x)) ** .5, lambda x: (x > 0).mean()]).round(2)
print(f(["y", "вид"])); print(f("вид", u[u.y >= 2025])); print(u[(u["вид"] == "дата другая/нет события")][["symbol", "t", "r", "возраст снимка", "сдвиг"]].assign(d=lambda x: pd.to_datetime(x.t, unit="ms").dt.date).drop(columns="t").to_string())
print(u[u["вид"] == "монеты не было на сайте"].groupby("symbol").r.agg(["size", "mean"]).round(1).T.to_string()); u.to_csv("results/audit23/unlock_known.csv", index=False)
