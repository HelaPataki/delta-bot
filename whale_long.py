"""«Крупный лонг против толпы»: фандинг за день повышен (лонги платят), а по счетам толпа в шортах, цена стоит → лонг. Найдено 27.12.2026 (precursor2). Соседи, выходы, одна позиция на монету; MODE=fetch — L/S за 2022–24 для дней-кандидатов (независимая проверка)."""
import os, sys, warnings, numpy as np, pandas as pd; warnings.filterwarnings("ignore")
NC = set(open("results/candle15_brk/noncoin.txt").read().split()) | {"BTCUSDT", "ETHUSDT"}; EXS = ((20, 10, 14), (20, 20, 30), (50, 10, 14), (50, 20, 30), (999, 1, 7)); OUT = "results/whale_long/ls_old.csv.gz"
def tr(o, h, l, c, f, i, a, cb, n, st=15):
    e = o[i + 1]; pk, fu = e, 0; z = min(i + 1 + n, len(o))
    for j in range(i + 1, z):
        sp = max(e * (1 - st / 100), pk * (1 - cb / 100) if pk >= e * (1 + a / 100) else 0)
        if l[j] <= sp: return (min(sp, o[j]) / e - 1) * 100 - fu - .3, j
        fu += f[j]; pk = max(pk, h[j])
    return (c[z - 1] / e - 1) * 100 - fu - .3, z - 1
def load(p, lo, hi):
    d = pd.read_csv(p); d = d[~d.s.isin(NC)].sort_values(["s", "t"]); R = []
    for s, g in d.groupby("s", sort=False):
        o, h, l, c, q = (g[x].to_numpy(float) for x in "ohlcq"); f0 = g.f.to_numpy(float); f = np.nan_to_num(f0); t = g.t.to_numpy(); N = len(g)
        for i in np.flatnonzero((f >= .05) & (q >= 1e6)):
            if i < 30 or i + 2 >= N or not lo <= pd.Timestamp(t[i], unit="ms").year <= hi: continue
            r = {"s": s, "t": t[i], "y": pd.Timestamp(t[i], unit="ms").year, "f": f[i], "f3": f[max(0, i - 2):i + 1].sum(), "m1": c[i] / c[i - 1] - 1, "m3": c[i] / c[i - 3] - 1, "m7": c[i] / c[i - 7] - 1, "m30": c[i] / c[i - 30] - 1, "q": q[i], "up7": h[i + 1:i + 8].max() / o[i + 1] - 1, "dn7": l[i + 1:i + 8].min() / o[i + 1] - 1}
            if "ls" in g: r.update({k: g[k].iat[i] for k in ("ls", "tp", "ta")}, oi1=g.oi.iat[i] / g.oi.iat[i - 1] - 1, oc=g.oiv.iat[i] / g.cap.iat[i] / 1e4)
            for e in EXS: r[f"r{e}"], j = tr(o, h, l, c, f, i, *e); r[f"j{e}"] = int(t[j])
            R.append(r)
    return pd.DataFrame(R)
if os.environ.get("MODE") == "fetch":
    from concurrent.futures import ProcessPoolExecutor
    import pump_life as PL
    X = load("results/alts_down/daily.csv.gz", 2021, 2024); X = X[X.m1.abs() < .1]; print(len(X))
    def one(a):
        s, g = a
        try: m = PL.metrics(s, [pd.Timestamp(t, unit="ms").date() for t in g.t])
        except Exception as e: print(s, repr(e)); return pd.DataFrame()  # noqa: BLE001
        if m is None: return pd.DataFrame()
        m["t"] = (m.t // 86400000 * 86400000).astype("int64"); z = m.groupby("t").mean(); z["s"] = s; return z.reset_index()
    with ProcessPoolExecutor(6) as ex: R = pd.concat(list(ex.map(one, list(X.groupby("s")))))
    os.makedirs("results/whale_long", exist_ok=True); R.to_csv(OUT, index=False, float_format="%.6g"); print(len(R), R.columns.tolist()); sys.exit()
def pick(X, e):
    last, k = {}, []
    for a, s, t, j in zip(X.index, X.s, X.t, X[f"j{e}"]):
        if t >= last.get(s, 0): k.append(a); last[s] = j
    return X.loc[k]
def show(n, X, e=EXS[0], one=True):
    o = []
    for y in sorted(X.y.unique()):
        z = X[X.y == y]; z = pick(z, e) if one else z; v = z[f"r{e}"].dropna()
        if len(v) < 12: o.append(f"{y}: — ({len(v)})"); continue
        u = (v - v.mean()).groupby(z.t // (7 * 864 * 10**5)).sum(); o.append(f"{y}: {v.mean():+5.1f}±{(u**2).sum()**.5/len(v):3.1f} без3 {v.drop(v.nlargest(3).index).mean():+5.1f} ({len(v)}, {(v>0).mean():.0%}) +50 {(z.up7>=.5).mean():3.0%}")
    print(f"{n:40}", " | ".join(o))
if __name__ == "__main__":
    A = load("results/slide26/all.csv.gz", 2025, 2026); B = (A.f >= .1) & (A.m1.abs() < .05)
    print("L/S при фандинге ≥0.1, цена день <5%"); [show(f"L/S {a}–{b}", A[B & A.ls.between(a, b)]) for a, b in ((0, .5), (.5, .7), (.7, .85), (.85, 1), (1, 1.3), (1.3, 2), (2, 99))]
    print("фандинг, L/S<0.8"); [show(f"фандинг {a}–{b}", A[A.f.between(a, b) & (A.m1.abs() < .05) & (A.ls < .8)]) for a, b in ((.05, .07), (.07, .1), (.1, .15), (.15, .25), (.25, .5), (.5, 9))]
    print("ход дня, фандинг≥0.1, L/S<0.8"); [show(f"день {a:+.0%}..{b:+.0%}", A[(A.f >= .1) & A.m1.between(a, b) & (A.ls < .8)]) for a, b in ((-1, -.1), (-.1, -.05), (-.05, 0), (0, .05), (.05, .1), (.1, .2), (.2, 9))]
    M = (A.f >= .1) & (A.m1.abs() < .1) & (A.ls < .8); print("выходы"); [show(str(e), A[M], e) for e in EXS]; print("прочее"); show("топы >1.2", A[M & (A.tp > 1.2)]); show("топы <1.2", A[M & (A.tp <= 1.2)]); show("OI/капа ≥10", A[M & (A.oc >= 10)]); show("OI/капа <10", A[M & (A.oc < 10)]); show("рост 7д <20%", A[M & (A.m7 < .2)]); show("рост 7д ≥20%", A[M & (A.m7 >= .2)]); show("фандинг 3д ≥0.3", A[M & (A.f3 >= .3)])
    if os.path.exists(OUT):
        O = load("results/alts_down/daily.csv.gz", 2021, 2024); L = pd.read_csv(OUT); L.columns = [c if c in ("s", "t") else "z_" + c for c in L.columns]; print(L.columns.tolist()); print("НЕЗАВИСИМО 2021–24"); lc = [c for c in L if "ls" in c or "glob" in c or "all" in c]; O = O.merge(L.rename(columns={os.environ.get("LSCOL", lc[0] if lc else L.columns[-2]): "ls"}), on=["s", "t"], how="left"); O.index = range(len(O))
        for a, b in ((0, .7), (.7, 1), (1, 1.5), (1.5, 99)): show(f"L/S {a}–{b}, фанд≥0.1, день<5%", O[(O.f >= .1) & (O.m1.abs() < .05) & O.ls.between(a, b)])
        for e in EXS: show(f"L/S<0.8, день<10% {e}", O[(O.f >= .1) & (O.m1.abs() < .1) & (O.ls < .8)], e)
