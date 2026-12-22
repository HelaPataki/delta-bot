"""
Новостной шорт: фильтр по обороту и возрасту монеты НА ДЕНЬ ВХОДА (22.12.2026). Годы 2024, 2025, 2026; стоп 40%, 5 дней, вход 00:00 UTC.
ПРИЗНАКИ (известны до входа): оборот фьючерса — медиана за 7 дней ДО дня падения, $M; место по этому обороту среди всех перпов в тот день;
  возраст — дней с первой дневной свечи фьючерса. Итог — с фандингом, если просто держать («120ч» из net.csv).
ЗАМЫСЕЛ: догадка про «топ-250» найдена на 2025–26, поэтому честная проверка — 2024.
"""
import os
import numpy as np, pandas as pd
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
import history as Hst, hacks as HK, tradfi
OUT = "results/news_filter"; os.makedirs(OUT, exist_ok=True)
D = 86400_000
T = []
for y, p in ((2024, "results/news_2024"), (2025, "results/news_2025"), (2026, "results/news_2026all")):
    if os.path.exists(f"{p}/net.csv"): T.append(pd.read_csv(f"{p}/net.csv").assign(год=y))
T = pd.concat(T, ignore_index=True)
dec = set(T.loc[T["вход"] >= pd.Timestamp("2026-12-02").timestamp() * 1000, "монета"])
def load(s):
    try: k = HK.daily(s, dt.date(2022, 1, 1), dt.date(2026, 12, 31) if s in dec else dt.date(2026, 11, 30))
    except Exception: k = None  # noqa: BLE001
    return s, k
syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI]
with ThreadPoolExecutor(20) as ex: K = {s: k for s, k in ex.map(load, syms) if k is not None and len(k)}
print("монет", len(K), flush=True)
V = pd.DataFrame({s: k.set_index("t").qv for s, k in K.items()}).sort_index()
M7 = V.rolling(7, min_periods=3).median()                     # включает текущий день → берём строку за день ДО падения
RK = M7.rank(axis=1, ascending=False)
for i, r in T.iterrows():
    d = int(r["вход"]) - 2 * D; s = r["монета"]                # вход = день падения + 1; d = день до падения
    if s in M7 and d in M7.index:
        T.loc[i, ["оборот $M", "место", "возраст"]] = [M7.at[d, s] / 1e6, RK.at[d, s], (d - K[s].t.iloc[0]) / D]
        T.loc[i, "доля места"] = RK.at[d, s] / RK.loc[d].count()
T.to_csv(f"{OUT}/trades.csv", index=False)
print("без признаков", T["место"].isna().sum())
def tab(c, bins):
    g = T.groupby([pd.cut(T[c], bins), "год"], observed=True)["120ч"].agg(["size", "mean", lambda x: (x < -38).mean() * 100]).round(1)
    g.columns = ["n", "средняя", "стопов %"]; return g.unstack().to_markdown()
def dep(x):
    eq = pk = 100.; dd = 0.
    for _, g in x.sort_values("вход").groupby("вход"): eq *= 1 + g["120ч"].sum() / 800; pk = max(pk, eq); dd = max(dd, 1 - eq / pk)
    return eq, dd * 100
L = [__doc__, "", T.groupby("год")["120ч"].agg(["size", "mean", "median"]).round(2).to_markdown(), ""]
for c, b in (("оборот $M", [0, 5, 10, 20, 50, 1e6]), ("место", [0, 50, 100, 200, 300, 2000]), ("доля места", [0, .25, .5, .75, 1.01]), ("возраст", [-1, 30, 90, 180, 365, 9999])):
    L += [f"## {c}", "", tab(c, b), ""]
rows = []
F = {"без фильтра": T["120ч"] > -999}
for x in (5, 10, 20, 30, 50): F[f"оборот ≥ ${x}M"] = T["оборот $M"] >= x
for x in (100, 150, 200, 250): F[f"место ≤ {x}"] = T["место"] <= x
for x in (30, 60, 90, 180, 365): F[f"возраст ≥ {x} дн"] = T["возраст"] >= x
for x in (90, 180):
    for v in (10, 20): F[f"возраст ≥ {x} и оборот ≥ ${v}M"] = (T["возраст"] >= x) & (T["оборот $M"] >= v)
for n, m in F.items():
    r = {"фильтр": n}
    for y in sorted(T["год"].unique()):
        x = T[m & (T["год"] == y)]; e = dep(x); r.update({f"{y} n": len(x), f"{y} ср": x["120ч"].mean(), f"{y} $": e[0], f"{y} DD": e[1]})
    rows.append(r)
L += ["## Фильтры", "", pd.DataFrame(rows).round(1).to_markdown(index=False)]
open(f"{OUT}/summary.md", "w").write("\n".join(L)); print("\n".join(L))
