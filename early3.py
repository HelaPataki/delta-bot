"""Тихий набор у дна: цена ≤ +20% от минимума 14 дней, чистые покупки за 14 дней ≥ 0, OI за 14 дней ≥ 0, L/S < 1 → лонг. Независимая проверка 2022–24 (MODE=fetch — metrics дней-кандидатов), соседи, монеты Анастасии, слоты."""
import os, sys, warnings, numpy as np, pandas as pd; warnings.filterwarnings("ignore")
from whale_long import tr, NC
OUT = "results/whale_long/early_old.csv.gz"; EXS = ((50, 20, 30, 15), (20, 10, 14, 15), (100, 30, 30, 15), (50, 20, 30, 20)); D = 86400000
def base(p, lo, hi, up=1.3, bmin=-1.):
    d = pd.read_csv(p); d = d[~d.s.isin(NC)].sort_values(["s", "t"]).reset_index(drop=True); g = d.groupby("s", sort=False); R = lambda c, n, f: g[c].transform(lambda v: getattr(v.rolling(n, min_periods=max(2, n * 2 // 3)), f)())
    d["f"] = d.f.fillna(0); d["lo14"], d["hi30"] = R("l", 14, "min"), R("h", 30, "max"); d["cv"] = (2 * d.tb - 1) * d.q
    for k in (7, 10, 14, 20, 30): d[f"b{k}"] = R("cv", k, "sum") / R("q", k, "sum") * 100
    d["sp"] = d.h / d.o - 1; d["imp"] = R("sp", 30, "max"); d["n"] = g.cumcount(); d["y"] = pd.to_datetime(d.t, unit="ms").dt.year; d["от дна"] = d.c / d.lo14 - 1
    if "oi" in d: d["oi14"], d["oi7"], d["oc"] = g.oi.pct_change(14), g.oi.pct_change(7), d.oiv / d.cap / 1e4
    E = d[(d["от дна"] <= up - 1) & (d.q >= 1e6) & (d.n >= 31) & d.y.between(lo, hi) & (d.b14 >= bmin)].copy(); return d, E
def trades(d, E):
    rows = {}; I0 = {s: z.index.to_numpy() for s, z in E.groupby("s")}
    for s, z in d.groupby("s", sort=False):
        if s not in I0: continue
        o, h, l, c, f = (z[x].to_numpy(float) for x in "ohlcf"); t = z.t.to_numpy(); b = z.index[0]
        for i in I0[s]:
            k = i - b
            if k + 8 >= len(z): continue
            r = [h[k + 1:k + 31].max() / o[k + 1] - 1, l[k + 1:k + 15].min() / o[k + 1] - 1]
            for e in EXS: v, j = tr(o, h, l, c, f, k, *e); r += [v, int(t[j])]
            rows[i] = r
    return E.join(pd.DataFrame.from_dict(rows, orient="index", columns=["up", "dn"] + [x for e in EXS for x in (f"r{e}", f"j{e}")]), how="inner")
def pick(X, e):
    last, k = {}, []
    for a, s, t, j in zip(X.index, X.s, X.t, X[f"j{e}"]):
        if t >= last.get(s, 0): k.append(a); last[s] = j
    return X.loc[k]
def show(n, X, e=EXS[0]):
    o = []
    for y in sorted(X.y.unique()):
        z = pick(X[X.y == y], e); v = z[f"r{e}"]
        if len(v) < 10: o.append(f"{y}: — ({len(v)})"); continue
        u = (v - v.mean()).groupby(z.t // (7 * D)).sum(); o.append(f"{y}: {v.mean():+5.1f}±{(u**2).sum()**.5/len(v):3.1f} б3 {v.drop(v.nlargest(3).index).mean():+5.1f} ({len(v)},{(v>0).mean():.0%}) +100:{(z.up>=1).mean():.0%}")
    print(f"{n:44}", " | ".join(o), flush=True)
if os.environ.get("MODE") == "fetch3":
    from concurrent.futures import ProcessPoolExecutor
    import pump_life as PL
    d, E = base("results/alts_down/daily.csv.gz", 2022, 2024, 1.2, 0.); print("кандидатов", len(E))
    def one(a):
        s, ts = a
        try: m = PL.metrics(s, sorted({pd.Timestamp(int(t) - k * D, unit="ms").date() for t in ts for k in (0, 14)}))
        except Exception as e: print(s, repr(e)); return pd.DataFrame()  # noqa: BLE001
        if m is None: return pd.DataFrame()
        m["t"] = (m.t // D * D).astype("int64"); z = m.groupby("t").agg(oi=("oi", "last"), oiv=("oi_usd", "last"), ls=("glob", "mean"), tp=("top_pos", "mean")); z["s"] = s; return z.reset_index()
    with ProcessPoolExecutor(16) as ex: R = pd.concat(list(ex.map(one, [(s, list(g.t)) for s, g in E.groupby("s")])))
    R.to_csv(OUT, index=False, float_format="%.6g"); print(len(R)); sys.exit()
if __name__ == "__main__":
    d, E = base("results/slide26/all.csv.gz", 2025, 2026); E = trades(d, E); S = (E["от дна"] <= .2) & (E.b14 >= 0) & (E.oi14 >= 0) & (E.ls < 1)
    if len(sys.argv) == 1:
        [show(f"ПРАВИЛО {e}", E[S], e) for e in EXS]; w = lambda **k: E[(E["от дна"] <= k.get("up", .2)) & (E[k.get("b", "b14")] >= k.get("bm", 0)) & (E.oi14 >= k.get("oi", 0)) & (E.ls < k.get("ls", 1)) & (E.ls >= k.get("l0", 0))]
        for a in (.05, .1, .15, .25, .3): show(f"от дна ≤{a:.0%}", w(up=a))
        for a in (-.6, -.3, .3, .6, 1): show(f"покупки14 ≥{a}%", w(bm=a))
        for a in ("b7", "b10", "b20", "b30"): show(f"покупки за {a}", w(b=a))
        for a in (-.2, -.1, .1, .2, .4): show(f"OI14 ≥{a:+.0%}", w(oi=a))
        for a, b in ((0, .5), (.5, .7), (.7, .85), (.85, 1), (1, 1.2), (1.2, 1.6), (1.6, 99)): show(f"L/S {a}–{b}", w(l0=a, ls=b))
        show("+ OI/капа ≥10", E[S & (E.oc >= 10)]); show("+ OI/капа <10", E[S & (E.oc < 10)]); show("+ рывок ≥25% за 30д", E[S & (E.imp >= .25)]); show("без рывка", E[S & (E.imp < .25)]); show("без L/S и OI: только покупки", E[(E["от дна"] <= .2) & (E.b14 >= 0)])
        P = pick(E[S], EXS[0]); P["в"] = pd.to_datetime(P.t + D, unit="ms").dt.strftime("%d.%m.%y"); print(P.sort_values(f"r{EXS[0]}", ascending=False)[["s", "в", "ls", "b14", "oi14", "up", f"r{EXS[0]}"]].head(22).round(2).to_string(index=False))
        for s in ("BRUSDT", "QUSDT", "AINUSDT", "BTWUSDT", "MAGMAUSDT", "EVAAUSDT"): print(s, "сигналы:", [(v, round(r)) for v, r in P[P.s == s][["в", f"r{EXS[0]}"]].to_numpy()])
        if os.path.exists(OUT):
            d2, O = base("results/alts_down/daily.csv.gz", 2022, 2024, 1.2, -.3); L = pd.read_csv(OUT); a = L.rename(columns={"oi": "oi0"}); O = O.reset_index().merge(a, on=["s", "t"], how="left"); z = L[["s", "t", "oi"]].assign(t=L.t + 14 * D); O = O.merge(z, on=["s", "t"], how="left").set_index("index"); O["oi14"] = O.oi0 / O.oi - 1; O = trades(d2, O); print("\nНЕЗАВИСИМО 2022–24, есть данные", O.ls.notna().mean().round(2)); T_ = (O.b14 >= 0) & (O.oi14 >= 0)
            [show(f"ПРАВИЛО {e}", O[T_ & (O.ls < 1)], e) for e in EXS]; show("ПРАВИЛО + рывок ≥25%", O[T_ & (O.ls < 1) & (O.imp >= .25)]); show("без рывка", O[T_ & (O.ls < 1) & (O.imp < .25)]); show("L/S 1–1.6", O[T_ & O.ls.between(1, 1.6)]); show("L/S >1.6", O[T_ & (O.ls > 1.6)]); show("OI14 <0, L/S<1", O[(O.b14 >= 0) & (O.oi14 < 0) & (O.ls < 1)]); show("покупки14 −0.3..0", O[(O.b14 < 0) & (O.oi14 >= 0) & (O.ls < 1)])
        sys.exit()
    import io, contextlib
    y = int(sys.argv[1]); P0 = {e: pick(E[S & (E.y == y)], e) for e in EXS}; P1 = {e: pick(E[(E["от дна"] <= .2) & (E.b14 >= 0) & (E.oc >= 10) & (E.y == y)], e) for e in EXS}; s_ = open("reserve_check.py").read(); EX_ = EXS
    with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("for HRS in")])
    HRS = 12; K["разблокировка"] = .5; B0 = Z.copy()
    def go(nm, P=None, e=None, k=.5, mx=2, pr=5.9):
        global Z, CT
        Z = B0
        if P is not None: K["тн"], MAXS["тн"], PR["тн"] = k, mx, pr; Z = pd.concat([B0, pd.DataFrame({"стратегия": "тн", "монета": P.s, "вход": P.t + 86400000, "выход": P[f"j{e}"] + 86400000, "r": P[f"r{e}"]})], ignore_index=True)
        CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); R = [sim(Z, i, .15, .5) for i in range(500)]; q = np.array([r[0] for r in R]); print(f"{y} {nm:44s} ср ${np.median(q):7,.0f} 5% ${np.percentile(q,5):6,.0f} худш ${q.min():6,.0f} проc {np.median([r[1] for r in R]):.0f}% | сделок {np.mean([sum(p[3]=='тн' for p in r[3]) for r in R]):.0f}", flush=True)
    go("бот сейчас"); [go(f"+ набор {e} ½ макс2", P0[e], e) for e in EX_]; go("+ набор четверть макс2", P0[EX_[0]], EX_[0], .25, 2); go("+ набор ½ макс1", P0[EX_[0]], EX_[0], .5, 1); go("+ покупки+OI/капа≥10 ½ макс2", P1[EX_[0]], EX_[0]); go("+ покупки+OI/капа≥10 четверть", P1[EX_[0]], EX_[0], .25, 2)
