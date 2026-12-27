"""«Тихий набор у дна» только с рывком ≥25% за 30 дней: что отличает удачные (27.12.2026). Трети признака по 2025, результат в 2025 и 2026; рядом та же проверка на более широкой группе (без L/S и OI) — если признак настоящий, он должен работать и там."""
import sys; ARG = sys.argv[1:]; sys.argv = ["x"]
import itertools, warnings, numpy as np, pandas as pd; warnings.filterwarnings("ignore")
import early3 as X
d, E = X.base("results/slide26/all.csv.gz", 2025, 2026); g = d.groupby("s", sort=False); D = 86400000
d["m1"] = g.c.pct_change(); n = d.groupby("s").cumcount(); d["iR"] = np.where(d.sp >= .25, n, np.nan); d["дней с рывка"] = n - d.groupby("s").iR.ffill(); d["рывок %"] = d.imp * 100
d["рывков 30д"] = (d.sp >= .25).groupby(d.s).transform(lambda v: v.rolling(30, min_periods=10).sum()); d["рывков 90д"] = (d.sp >= .25).groupby(d.s).transform(lambda v: v.rolling(90, min_periods=10).sum()); d["к верху 30д %"] = (d.c / d.hi30 - 1) * 100; d["от дна %"] = d["от дна"] * 100
for k in (3, 7, 14, 30): d[f"цена {k}д %"] = g.c.pct_change(k) * 100
d["размах 7д %"] = (g.h.transform(lambda v: v.rolling(7).max()) / g.l.transform(lambda v: v.rolling(7).min()) - 1) * 100; d["объём 3д к 14д"] = g.q.transform(lambda v: v.rolling(3).mean()) / g.q.transform(lambda v: v.rolling(14).mean()); d["оборот $M"] = d.q / 1e6; d["OI/капа %"] = d.oc; d["капа $M"] = d.cap; d["OI 14д %"] = d.oi14 * 100; d["OI 7д %"] = d.oi7 * 100; d["покупки 14д"] = d.b14; d["покупки 7д"] = d.b7; d["покупки 30д"] = d.b30; d["L/S"] = d.ls; d["L/S 7д %"] = g.ls.pct_change(7) * 100; d["L/S 14д %"] = g.ls.pct_change(14) * 100; d["топы"] = d.tp; d["топы/толпа"] = d.tp / d.ls; d["фандинг 7д"] = g.f.transform(lambda v: v.rolling(7).sum()); d["спот доля"] = d.sq / d.q; d["возраст"] = n
b = pd.read_csv("results/slide26/all.csv.gz", usecols=["s", "t", "c"]); b = b[b.s == "BTCUSDT"].set_index("t").c.sort_index()
if len(b): d["BTC 30д %"] = d.t.map(b.pct_change(30) * 100); d["BTC 7д %"] = d.t.map(b.pct_change(7) * 100)
al = d.groupby("t").m1.median().sort_index(); d["альты 14д %"] = d.t.map(al.rolling(14).sum() * 100)
F = ["дней с рывка", "рывок %", "рывков 30д", "рывков 90д", "к верху 30д %", "от дна %", "цена 3д %", "цена 7д %", "цена 14д %", "цена 30д %", "размах 7д %", "объём 3д к 14д", "оборот $M", "OI/капа %", "капа $M", "OI 14д %", "OI 7д %", "покупки 7д", "покупки 14д", "покупки 30д", "L/S", "L/S 7д %", "L/S 14д %", "топы", "топы/толпа", "фандинг 7д", "спот доля", "возраст", "альты 14д %"] + [c for c in ("BTC 30д %", "BTC 7д %") if c in d]
E = E.join(d[[f for f in F if f not in E]]); E = E[(E["от дна"] <= .2) & (E.b14 >= 0) & (E.imp >= .25)]; E = X.trades(d, E); e = X.EXS[0]; r = f"r{e}"; S = (E.oi14 >= 0) & (E.ls < 1); A = X.pick(E[S], e); W = X.pick(E, e); st = lambda v: f"{v.mean():+6.1f} ({len(v):3d},{(v>0).mean():4.0%},стоп {(v<-13).mean():.0%})" if len(v) > 5 else f"— ({len(v)})"
print("правило с рывком:", {y: st(A[A.y == y][r]) for y in (2025, 2026)}, "| шире (рывок+покупки):", {y: st(W[W.y == y][r]) for y in (2025, 2026)})
R = []
for f in F:
    q = A[A.y == 2025][f].quantile([1 / 3, 2 / 3]).to_numpy(); o = []
    for Z in (A, W): k = np.where(Z[f].isna(), -1, np.searchsorted(q, Z[f].fillna(0))); o.append([[Z[(k == i) & (Z.y == y)][r] for i in range(3)] for y in (2025, 2026)])
    m = [[v.mean() if len(v) > 4 else np.nan for v in y] for z in o for y in z]; hi = [x[2] - x[0] for x in m]; same = min(abs(np.array(hi))) if (np.array(hi) > 0).all() or (np.array(hi) < 0).all() else 0; R.append((same, f, q, m, [len(v) for v in o[0][1]]))
print("\nпризнак: пороги | правило 25 низ/сред/верх | правило 26 | шире 25 | шире 26 — сверху те, что тянут в одну сторону во всех четырёх")
for s_, f, q, m, l in sorted(R, key=lambda x: -x[0]): print(f"{f:16} {s_:4.1f} {np.round(q, 2)!s:20}", " | ".join("/".join(f"{v:+.0f}" for v in x) for x in m), l)
C = {}
for s_, f, q, m, l in R:
    for nm, w in ((f"{f}≥{q[0]:.3g}", E[f] >= q[0]), (f"{f}≥{q[1]:.3g}", E[f] >= q[1]), (f"{f}<{q[0]:.3g}", E[f] < q[0]), (f"{f}<{q[1]:.3g}", E[f] < q[1])): C[nm] = w
T = []
for k in (1, 2):
    for cc in itertools.combinations(C, k):
        w = S.copy()
        for c in cc: w &= C[c]
        v = [X.pick(E[w & (E.y == y)], e)[r] for y in (2025, 2026)]
        if min(map(len, v)) < 25: continue
        T.append((" & ".join(cc), k, *(x for z in v for x in (z.mean(), z.mean() / z.std() * len(z) ** .5, z.drop(z.nlargest(3).index).mean(), (z < -13).mean(), len(z)))))
T = pd.DataFrame(T, columns=["усл", "k", "a", "ta", "a3", "aст", "na", "b", "tb", "b3", "bст", "nb"]); T["m"] = T[["ta", "tb"]].min(axis=1); pd.set_option("display.width", 220, "display.max_colwidth", 70); print("\nвариантов", len(T), "корреляция годов", T.a.corr(T.b).round(2), "| лучшие 10% по 2025 дали в 2026:", T[T.a >= T.a.quantile(.9)].b.mean().round(1), "против всех", T.b.mean().round(1))
print(T[T.k == 1].sort_values("m", ascending=False).head(12).round(2).to_string(index=False)); print(T[T.k == 2].sort_values("m", ascending=False).head(15).round(2).to_string(index=False))
