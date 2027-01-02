"""Чем закрывшиеся гэпы выходных отличаются от незакрывшихся (02.01.2027). ЗАДАНО ДО ЗАПУСКА.
Признаки известны к понедельнику 00:00 UTC (дневная панель slide26, последний день — воскресенье). Границы (крайние 10/20/33%) — только по 2025, проверка — 2026. Лонги и шорты отдельно.
Итоги: 1:2 (о0.5), без стопа (r), стоп 15. Ошибка — по неделям. Случайность: те же фильтры на перемешанных внутри недели исходах. Затем пары лучших и дерево решений (бустинг), обученное на 2025."""
import numpy as np, pandas as pd, re, warnings; warnings.filterwarnings("ignore")
D = 86400000; x = pd.read_parquet("results/crypto_gap/all.parquet"); nc = set(re.findall(r"[^\s,]+", open("results/candle15_brk/noncoin.txt").read())); x = x[~x.s.isin(nc) & ~x.s.str.replace("USDT", "").isin(nc) & x["полн"] & (x.q7 >= 1e6) & (x["дни"] == "utc") & (x.wd == 0)].copy()
d = pd.read_csv("results/slide26/all.csv.gz").sort_values(["s", "t"]); d = d[(d.q > 0) & (d.c > 0)]; g = d.groupby("s", sort=False); R = lambda k, n, f="median": getattr(g[k].transform(lambda v: v.shift(2).rolling(n, min_periods=max(3, n // 3)), ) if False else g[k].shift(2).groupby(d.s).rolling(n, min_periods=max(3, n // 3)), f)().reset_index(level=0, drop=True)
F = pd.DataFrame({"s": d.s, "t": d.t + D})
F["толпа L/S"] = d.ls; F["толпа L/S: изм. за выходные"] = d.ls / g.ls.shift(2); F["крупные позиции L/S"] = d.tp; F["крупные − толпа"] = d.tp / d.ls; F["крупные: изм. за выходные"] = d.tp / g.tp.shift(2); F["крупные счета"] = d.ta
F["фандинг вс"] = d.f; F["фандинг 3 дня"] = g.f.transform(lambda v: v.rolling(3, min_periods=1).mean()); F["фандинг 7 дней"] = g.f.transform(lambda v: v.rolling(7, min_periods=3).mean())
F["OI: изм. за выходные"] = d.oi / g.oi.shift(2); F["OI: изм. за 7 дней"] = d.oi / g.oi.shift(7); F["OI $"] = d.oiv; F["OI / капа"] = d.oiv / (d.cap * 1e6); F["капа"] = d.cap
qw = d.q + g.q.shift(1); F["объём выходных к будням"] = qw / 2 / R("q", 10); F["объём вс к сб"] = d.q / g.q.shift(1); F["оборот / капа"] = qw / (d.cap * 1e6); F["оборот $"] = qw; F["спот / фьючерс"] = d.sq / d.q
F["покупки тейкеров вс"] = d.tb; F["покупки тейкеров выходные"] = (d.tb * d.q + g.tb.shift(1) * g.q.shift(1)) / qw; F["объём / OI"] = qw / d.oiv
F["рост 7 дней до пт"] = g.c.shift(2) / g.c.shift(9); F["рост 30 дней до пт"] = g.c.shift(2) / g.c.shift(32); F["рост в пт"] = g.c.shift(2) / g.c.shift(3); F["вс: ход за день"] = d.c / g.c.shift(1)
F["от максимума 90 дней"] = d.c / g.h.transform(lambda v: v.rolling(90, min_periods=20).max()); F["от минимума 30 дней"] = d.c / g.l.transform(lambda v: v.rolling(30, min_periods=10).min()); ch = g.c.pct_change(); u = ch.clip(lower=0).groupby(d.s).transform(lambda v: v.ewm(alpha=1 / 14, min_periods=10).mean()); n_ = (-ch.clip(upper=0)).groupby(d.s).transform(lambda v: v.ewm(alpha=1 / 14, min_periods=10).mean()); F["RSI"] = 100 - 100 / (1 + u / n_)
vol = ch.groupby(d.s).transform(lambda v: v.shift(2).rolling(20, min_periods=8).std()) * 100; F["волатильность 20 дней"] = vol; F["возраст, дней"] = g.cumcount()
b = d[d.s == "BTCUSDT"].set_index("t").c; F["BTC за выходные"] = F.t.map(lambda t: b.get(t - D, np.nan) / b.get(t - 3 * D, np.nan)); F["BTC за 7 дней"] = F.t.map(lambda t: b.get(t - D, np.nan) / b.get(t - 8 * D, np.nan))
mv = (d.c / g.c.shift(2) - 1) * 100; F["рынок за выходные, %"] = F.t.map(mv.groupby(F.t).median()); F["_mv"] = mv
X = x.merge(F, on=["s", "t"], how="inner"); X["гэп, %"] = X.w.abs(); X["гэп / волатильность"] = X.w.abs() / X["волатильность 20 дней"]; X["гэп сверх рынка, %"] = (X.w - X["рынок за выходные, %"]) * np.sign(X.w); X["y"] = pd.to_datetime(X.t, unit="ms").dt.year; X = X[X.y.isin((2025, 2026))].reset_index(drop=True)
FE = [c for c in X.columns if c in set(F.columns) - {"s", "t", "_mv"} or c.startswith("гэп")]; print("сделок", X.y.value_counts().to_dict(), "признаков", len(FE)); E = {"1:2": "о0.5", "без стопа": "r", "стоп15": "ст15"}
def wk(q, c): m = q.groupby("t")[c].mean(); return m.mean(), m.std() / max(len(m), 2) ** .5, len(m)
# 1. чем отличаются: медианы у закрывшихся и нет
print("\nМедианы: закрылись / не закрылись (2025 | 2026), AUC")
def auc(a, y): r = a.rank(); n1 = y.sum(); n0 = (~y).sum(); return (r[y].sum() - n1 * (n1 + 1) / 2) / max(n1 * n0, 1)
for sd, n in ((1, "ЛОНГ"), (-1, "ШОРТ")):
    o = []
    for k in FE:
        z = []
        for y in (2025, 2026): q = X[(X.sd == sd) & (X.y == y) & X[k].notna()]; z += [q[k][q["закрыт"]].median(), q[k][~q["закрыт"]].median(), auc(q[k], q["закрыт"])]
        o.append([k, *z])
    o = pd.DataFrame(o, columns=["признак", "да25", "нет25", "auc25", "да26", "нет26", "auc26"]); o["сила"] = np.where((o.auc25 - .5) * (o.auc26 - .5) > 0, np.minimum((o.auc25 - .5).abs(), (o.auc26 - .5).abs()), 0); print(n); print(o.sort_values("сила", ascending=False).head(12).round(3).to_string(index=False))
# 2. фильтры
def scan(X, cols=E, full=True):
    o = []
    for sd in (1, -1):
        A, B = X[(X.sd == sd) & (X.y == 2025)], X[(X.sd == sd) & (X.y == 2026)]
        for k in FE:
            for p in (.1, .2, .33):
                lo, hi = A[k].quantile(p), A[k].quantile(1 - p)
                for nm, f in (("≤", lo), ("≥", hi)):
                    a, b = (A[A[k] <= f], B[B[k] <= f]) if nm == "≤" else (A[A[k] >= f], B[B[k] >= f])
                    if len(a) < 100 or len(b) < 100: continue
                    for en, c in cols.items(): m1, s1, n1 = wk(a, c); m2, s2, n2 = wk(b, c); o.append(["лонг" if sd > 0 else "шорт", k, nm, f, en, len(a), a[c].mean(), m1, m1 / s1, len(b), b[c].mean(), m2, m2 / s2, b["закрыт"].mean()])
    return pd.DataFrame(o, columns=["ст", "признак", "", "порог", "выход", "n25", "ср25", "нед25", "t25", "n26", "ср26", "нед26", "t26", "закр26"])
S = scan(X); P = S[(S["t25"] >= 2)]; print(f"\nфильтров {len(S)}; с t≥2 в 2025: {len(P)}, из них в 2026 t≥2: {(P.t26>=2).sum()}, t≥1: {(P.t26>=1).sum()}, плюс: {(P.t26>0).mean():.0%}")
S["мин t"] = S[["t25", "t26"]].min(axis=1); pd.set_option("display.width", 240, "display.max_rows", 200); print(S.sort_values("мин t", ascending=False).head(25).round(2).to_string(index=False))
rng = np.random.default_rng(1); q = []
for i in range(6):
    Y = X.copy(); c_ = ["о0.5", "r", "ст15"]; idx = Y.groupby(["t", "sd"]).apply(lambda z: pd.Series(rng.permutation(z.index), index=z.index)).reset_index(level=[0, 1], drop=True).sort_index(); Y[c_] = X.loc[idx.values, c_].to_numpy(); s = scan(Y); m = s[["t25", "t26"]].min(axis=1); q.append((round(m.max(), 2), int((m >= 1.5).sum()), int((m >= 2).sum())))
m = S["мин t"]; print("случайность (лучший мин t, сколько ≥1.5, ≥2):", q, "| на деле:", round(m.max(), 2), int((m >= 1.5).sum()), int((m >= 2).sum()))
# 3. пары
print("\nПары (лучшие по 2025 среди 1:2 и стоп15), проверка 2026"); o = []
for sd in (1, -1):
    for en, c in E.items():
        A, B = X[(X.sd == sd) & (X.y == 2025)], X[(X.sd == sd) & (X.y == 2026)]; T = S[(S["ст"] == ("лонг" if sd > 0 else "шорт")) & (S["выход"] == en)].sort_values("t25", ascending=False).drop_duplicates("признак").head(12).to_dict("records"); f = lambda Z, r: (Z[r["признак"]] <= r["порог"]) if r[""] == "≤" else (Z[r["признак"]] >= r["порог"])
        for i in range(len(T)):
            for j in range(i):
                a, b_ = A[f(A, T[i]) & f(A, T[j])], B[f(B, T[i]) & f(B, T[j])]
                if len(a) >= 80 and len(b_) >= 80: m1, s1, _ = wk(a, c); m2, s2, _ = wk(b_, c); o.append(["лонг" if sd > 0 else "шорт", en, T[j]["признак"] + T[j][""] + f"{T[j]['порог']:.3g}", T[i]["признак"] + T[i][""] + f"{T[i]['порог']:.3g}", len(a), a[c].mean(), m1 / s1, len(b_), b_[c].mean(), m2, m2 / s2])
o = pd.DataFrame(o, columns=["ст", "выход", "1", "2", "n25", "ср25", "t25", "n26", "ср26", "нед26", "t26"]); print("топ по 2025:"); print(o.sort_values("t25", ascending=False).head(15).round(2).to_string(index=False)); print("пар", len(o), "доля плюс в 2026", (o.t26 > 0).mean().round(2), "t≥2", (o.t26 >= 2).sum())
# 4. бустинг
from sklearn.ensemble import HistGradientBoostingRegressor as GB
print("\nБустинг: обучен на одном году, проверен на другом; верхние 10% и топ-3 в неделю")
for tr, te in ((2025, 2026), (2026, 2025)):
    for en, c in E.items():
        A, B = X[X.y == tr], X[X.y == te].copy(); ff = FE + ["sd"]; p = 0
        for sd_ in range(5): p = p + GB(max_iter=150, learning_rate=.04, max_leaf_nodes=12, min_samples_leaf=150, l2_regularization=5, random_state=sd_, max_features=.5).fit(A[ff], A[c].clip(-60, 60)).predict(B[ff])
        B["p"] = p; z = B[B.p >= B.p.quantile(.9)]; t3 = B.sort_values("p", ascending=False).groupby("t").head(3); m1, s1, _ = wk(z, c); m2, s2, _ = wk(t3, c); print(f"{tr}→{te} {en:10} все {B[c].mean():+.2f} | верх 10% {z[c].mean():+.2f} нед {m1:+.2f}±{s1:.2f} | топ-3 {m2:+.2f}±{s2:.2f}")
