import numpy as np, pandas as pd
A = pd.read_csv("results/l3_why/all.csv.gz").replace([np.inf, -np.inf], np.nan); A["dt"] = pd.to_datetime(A.t, unit="ms"); A["год"] = A.dt.dt.year; A["w"] = A.t // (7 * 86400000)
st = pd.read_csv("results/alts_down/daily.csv.gz", usecols=["s", "t", "q"]); st["we"] = pd.to_datetime(st.t, unit="ms").dt.dayofweek >= 5; r = st.groupby(["s", "we"]).q.median().unstack(); A = A[~A["монета"].isin(r.index[(r[True] / r[False]) <= .25])]
F_ = A[A["фильтр"]].copy(); Y0 = "Y с10 т20 7д"; print("сигналов", len(A), "с боевым фильтром", len(F_), F_.groupby("год").size().to_dict())
def c(z, x=Y0): v = z[x]; return f"{v.mean():+.2f}±{v.std()/max(1,len(v))**.5:.2f}"
def y(z, x=Y0): return " ".join(f"{k%100}:{g[x].mean():+.1f}({len(g)})" for k, g in z.groupby("год"))
print("сейчас (стоп 10, тейк 20, 7 дней):", c(F_), y(F_), "плюс", round((F_[Y0] > 0).mean(), 2)); print("тейк 30:", c(F_, "Y с10 т30 7д"), y(F_, "Y с10 т30 7д"))
print("\n=== ВЫХОДЫ (все с боевым фильтром), отсортированы по худшей из половин"); Y = [x for x in A if x.startswith("Y ")]; a, b = F_[F_["год"] <= 2025], F_[F_["год"] == 2026]; T = pd.DataFrame({"до 2026": a[Y].mean(), "2026": b[Y].mean(), "всё": F_[Y].mean(), "медиана": F_[Y].median(), "худший год": F_.groupby("год")[Y].mean().min()}).round(2); T["мин"] = T[["до 2026", "2026"]].min(axis=1); print(T.sort_values("мин", ascending=False).head(14).to_string()); print("место нынешнего:", int((T["всё"] > T.loc[Y0, "всё"]).sum()) + 1, "из", len(T)); print("выбор на до-2026:", T["до 2026"].idxmax(), "→ 2026:", T.loc[T["до 2026"].idxmax(), "2026"])
print("\n=== КАК ИДЁТ СДЕЛКА: итог по тому, где цена через N часов")
for h in (1, 4, 12, 24, 48):
    v = F_[f"Z через {h}ч"]; m = F_[f"Z мин {h}ч"] > -10; m &= F_[f"Z макс {h}ч"] < 20; z = F_[m]; v = v[m]; rest = z[Y0]; now = v - .3; print(f"через {h}ч ещё открыты {len(z)}:", " | ".join(f"{n}: держать {rest[q].mean():+.1f}, закрыть {now[q].mean():+.1f} ({q.sum()})" for n, q in (("≤−5%", v <= -5), ("−5…−2", (v > -5) & (v <= -2)), ("−2…+2", v.abs() < 2), ("+2…+5", (v >= 2) & (v < 5)), ("≥+5", v >= 5))))
print("\n=== ПРИЗНАКИ (верхняя треть против нижней)"); F = [x for x in A if not x.startswith(("Y ", "Z ", "E ")) and x not in ("монета", "t", "r", "выход", "фильтр", "статус", "капа сейчас $M", "dt", "год", "w", "полный", "есть спот")]
v = F_[Y0]; o = []; g = np.random.default_rng(0)
def tt(x, v): q1, q2 = x.quantile([1/3, 2/3]); p, n = v[x >= q2], v[x <= q1]; return (p.mean() - n.mean()) / (p.var() / len(p) + n.var() / len(n)) ** .5 if len(p) > 20 and len(n) > 20 else 0
for f in F:
    x = F_[f]
    if x.notna().sum() < 300 or x.nunique() < 5: continue
    m = x.notna(); q1, q2 = x.quantile([1/3, 2/3]); hi, lo = F_[x >= q2], F_[x <= q1]; d = {k: hi[hi["год"].isin(k)][Y0].mean() - lo[lo["год"].isin(k)][Y0].mean() for k in ((2023, 2024), (2025,), (2026,))}; o.append((f, tt(x[m], v[m]), round(lo[Y0].mean(), 2), round(hi[Y0].mean(), 2), *[round(z, 1) for z in d.values()], all(z > 0 for z in d.values()) or all(z < 0 for z in d.values())))
R = pd.DataFrame(o, columns=["признак", "t", "нижняя", "верхняя", "разн 23–24", "разн 25", "разн 26", "знак везде"]).sort_values("t", key=abs, ascending=False); print(R.head(18).to_string(index=False))
mx = []; X = [F_[f] for f in R["признак"]]
for _ in range(200): pv = pd.Series(g.permutation(v.to_numpy()), index=v.index); mx.append(max(abs(tt(x[x.notna()], pv[x.notna()])) for x in X))
print("порог случайности (95% макс |t| при перемешивании):", round(np.quantile(mx, .95), 2), "медиана", round(np.median(mx), 2)); R.to_csv("results/l3_why/features.csv", index=False)
from sklearn.ensemble import HistGradientBoostingRegressor as GR
F_["p"] = np.nan
for c0 in pd.date_range("2025-07-01", "2026-12-01", freq="3MS"):
    te = (F_.dt >= c0) & (F_.dt < c0 + pd.DateOffset(months=3)); tr = A[A.dt < c0 - pd.Timedelta(days=8)]
    if te.sum(): F_.loc[te, "p"] = np.mean([GR(max_iter=80, learning_rate=.05, max_leaf_nodes=4, min_samples_leaf=40, l2_regularization=30, max_features=.3, random_state=s).fit(tr[F], tr[Y0]).predict(F_.loc[te, F]) for s in range(10)], axis=0)
z = F_[F_.p.notna()]; print("\nМОДЕЛЬ, тест с 07.2025:", len(z), "все", c(z), "| верхняя половина", c(z[z.p >= z.p.median()]), y(z[z.p >= z.p.median()]), "| нижняя", c(z[z.p < z.p.median()]), y(z[z.p < z.p.median()]), "| ранг-связь", round(z[["p", Y0]].corr("spearman").iloc[0, 1], 3))
print("\nбез фильтра крупных счетов:", c(A[~A["фильтр"]]), y(A[~A["фильтр"]]))
