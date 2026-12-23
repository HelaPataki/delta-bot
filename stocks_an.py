import numpy as np, pandas as pd
A = pd.read_csv("results/stocks/days.csv.gz"); A["d"] = pd.to_datetime(A.date); C = .2
from tradfi import TRADFI
f0 = A.groupby("s").d.min(); keep = [x for x in f0.index if x in TRADFI or f0[x] >= pd.Timestamp("2026-01-20")]; bad = [x for x in f0.index if x not in keep]; print("выброшено (старая крипта без торгов)", len(bad), bad[:12])
A = A[A.s.isin(keep)]; j = A[(A["ход1"].abs() > 60)][["s", "date", "ход1"]]; print("скачки >60% за день (сплиты/сбои)", len(j), j.sort_values("ход1").to_string() if len(j) < 25 else j.s.value_counts().head(12).to_dict())
for h in ("л1", "л3", "л5", "л10", "л20"): A.loc[A[h].abs() > 80, h] = np.nan
A = A[A["ход1"].abs() <= 60]; A = A[A["оборот $M"] >= 1]
A = A.sort_values(["s", "d"]); print(A.s.nunique(), len(A), A.d.min(), A.d.max()); print("акций по месяцам", A.groupby(A.d.dt.to_period("M").astype(str)).s.nunique().to_dict(), "оборот мед", A["оборот $M"].median().round(2))
A["пер"] = np.where(A.d < "2026-09-01", "до 09", "09–12"); H = [f"л{h}" for h in (1, 3, 5, 10, 20)]
def se(x, dates):                                                                # ошибка по дням: сделки одного дня связаны
    g = x.groupby(dates).mean(); return g.std() / max(1, len(g)) ** .5
def tab(M, nm):
    o = []
    for p in ("до 09", "09–12"):
        x = A[M & (A["пер"] == p)]; b = A[A["пер"] == p]
        o.append({"что": nm, "пер": p, "n": len(x), "акций": x.s.nunique(), **{h: f"{x[h].mean():+.2f}±{se(x[h].dropna(), x.d[x[h].notna()]):.2f} (−фон {x[h].mean()-b[h].mean():+.2f})" for h in H}})
    return o
O = tab(A.s == A.s, "фон, любой день (лонг, без комиссии)")
for liq in (1, 10):
    L = A["оборот $M"] >= liq
    for th in (5, 8, 12): O += tab(L & (A["ход1"] >= th), f"день ≥+{th}% об≥{liq}M"); O += tab(L & (A["ход1"] <= -th), f"день ≤−{th}% об≥{liq}M")
g = A.groupby("d")
for f in ("ход5", "ход20"):
    r = g[f].rank(pct=True); fr = A.d.dt.dayofweek == 4
    O += tab(fr & (r >= .8), f"{f} верх 20%"); O += tab(fr & (r <= .2), f"{f} низ 20%")
for n in (2, 7, 20): O += tab(A["дней"] == n, f"листинг +{n} торг. дн")
print(pd.DataFrame(O).to_markdown(index=False)); print(A.groupby("пер")[["ночь", "день"]].agg(["mean", "median", "size"]).round(3).to_string())

from tradfi import TRADFI
S = A[A["оборот $M"] >= 5]
print("худшие по фону: доля падающих акций", (A.groupby("s")["л20"].mean() < 0).mean()); b = A.groupby(A.d.dt.to_period("M").astype(str))[["л5", "л20"]].mean().round(2); print(b.T.to_string())
print("ночь/день обрезано", A[["ночь", "день"]].clip(-30, 30).groupby(A["пер"]).mean().round(3).to_string())
