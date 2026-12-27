"""Ранний вход: монета ещё у дна (≤ +20% от минимума 14 дней), а след уже есть. Гипотезы после BR, Q, AIN, BTW (27.12.2026): позиции не уходят на падении; за лонг доплачивают, хотя цена падает; недавний пробный рывок; толпа уходит в шорт раньше цены.
Подбор 2025, проверка 2026 (BR, Q, AIN, BTW — в 2026: выводы по 2026 чуть завышены). Одна позиция на монету, −0,3%, фандинг; ± по неделям."""
import itertools, warnings, numpy as np, pandas as pd; warnings.filterwarnings("ignore")
from whale_long import tr, NC
EXS = ((20, 10, 14, 15), (50, 20, 30, 15), (50, 20, 30, 10), (100, 30, 30, 15)); d = pd.read_csv("results/slide26/all.csv.gz"); d = d[~d.s.isin(NC)].sort_values(["s", "t"]).reset_index(drop=True); g = d.groupby("s", sort=False); R = lambda c, n, f: g[c].transform(lambda v: getattr(v.rolling(n, min_periods=max(2, n * 2 // 3)), f)())
d["f"] = d.f.fillna(0); d["f3"], d["f7"] = R("f", 3, "sum"), R("f", 7, "sum"); d["lo14"], d["hi30"] = R("l", 14, "min"), R("h", 30, "max"); d["oimax"] = R("oi", 30, "max"); d["oc"] = d.oiv / d.cap / 1e4; d["cv"] = (2 * d.tb - 1) * d.q; d["b14"] = R("cv", 14, "sum") / R("q", 14, "sum") * 100
for k in (3, 7, 14): d[f"m{k}"] = g.c.pct_change(k); d[f"oi{k}"] = g.oi.pct_change(k); d[f"ls{k}"] = g.ls.pct_change(k); d[f"tp{k}"] = g.tp.pct_change(k)
d["sp"] = d.h / d.o - 1; d["imp"] = R("sp", 30, "max"); d["n"] = g.cumcount(); d["y"] = pd.to_datetime(d.t, unit="ms").dt.year
E = d[(d.c <= 1.2 * d.lo14) & (d.q >= 1e6) & (d.n >= 31) & (d.y >= 2025) & d.ls.notna()].copy(); rows = {}
for s, z in d.groupby("s", sort=False):
    I = E.index[E.s == s]; 
    if not len(I): continue
    o, h, l, c, f = (z[x].to_numpy(float) for x in "ohlcf"); t = z.t.to_numpy(); b = z.index[0]
    for i in I:
        k = i - b
        if k + 15 >= len(z): continue
        r = [h[k + 1:k + 15].max() / o[k + 1] - 1, l[k + 1:k + 15].min() / o[k + 1] - 1]
        for e in EXS: v, j = tr(o, h, l, c, f, k, *e); r += [v, int(t[j])]
        rows[i] = r
E = E.join(pd.DataFrame.from_dict(rows, orient="index", columns=["up", "dn"] + [x for e in EXS for x in (f"r{e}", f"j{e}")]), how="inner"); print("ранних дней", E.groupby("y").size().to_dict())
def pick(X, e):
    last, k = {}, []
    for a, s, t, j in zip(X.index, X.s, X.t, X[f"j{e}"]):
        if t >= last.get(s, 0): k.append(a); last[s] = j
    return X.loc[k]
def st(X, e):
    z = pick(X, e); v = z[f"r{e}"]
    if len(v) < 25: return None
    u = (v - v.mean()).groupby(z.t // (7 * 864 * 10**5)).sum(); return v.mean(), v.mean() / ((u**2).sum()**.5 / len(v)), v.drop(v.nlargest(3).index).mean(), len(v), (z.up >= 1).mean(), (z.up >= .5).mean(), (z.dn <= -.3).mean()
C = {"фанд7 ≥0.35": E.f7 >= .35, "фанд7 ≥0.5": E.f7 >= .5, "фанд7 ≥0.8": E.f7 >= .8, "фанд3 ≥0.3": E.f3 >= .3, "OI14 ≥0": E.oi14 >= 0, "OI14 ≥+15%": E.oi14 >= .15, "OI7 ≥+10%": E.oi7 >= .1, "OI у макс 30д (≥85%)": E.oi >= .85 * E.oimax, "OI/капа ≥10": E.oc >= 10, "OI/капа ≥20": E.oc >= 20, "цена14 ≤−15%": E.m14 <= -.15, "цена7 ≤0": E.m7 <= 0, "рывок ≥25% за 30д": E.imp >= .25, "рывок ≥40% за 30д": E.imp >= .4, "отдала ≥30% от верха 30д": E.c <= .7 * E.hi30, "L/S <1": E.ls < 1, "L/S <0.7": E.ls < .7, "L/S −15% за 7д": E.ls7 <= -.15, "L/S −25% за 14д": E.ls14 <= -.25, "топы/толпа ≥1.5": E.tp / E.ls >= 1.5, "топы/толпа ≥2.5": E.tp / E.ls >= 2.5, "покупки14 ≥0": E.b14 >= 0}
def pr(n, w):
    print(f"{n:62}", end=""); 
    for e in EXS[:2]:
        for y in (2025, 2026): r = st(E[w & (E.y == y)], e); print(f"| {r[0]:+5.1f} t{r[1]:+4.1f} б3 {r[2]:+5.1f} n{r[3]} " + (f"+100:{r[4]:.0%} +50:{r[5]:.0%} −30:{r[6]:.0%} " if e == EXS[0] else "") if r else "| — ", end="")
    print()
print("сделка 20/10/14 (2025|2026), потом 50/20/30; шансы за 14 дней"); pr("все ранние", E.y > 0); [pr(n, w) for n, w in C.items()]
T = []
for k in (2, 3, 4):
    for cc in itertools.combinations(C, k):
        w = E.y > 0
        for c in cc: w = w & C[c]
        if (w & (E.y == 2025)).sum() < 60 or (w & (E.y == 2026)).sum() < 60: continue
        for e in EXS:
            a = st(E[w & (E.y == 2025)], e); b = st(E[w & (E.y == 2026)], e)
            if a and b: T.append((" & ".join(cc), e, a[0], a[1], a[2], a[3], a[4], b[0], b[1], b[2], b[3], b[4]))
T = pd.DataFrame(T, columns=["усл", "вых", "a", "ta", "a3", "na", "a100", "b", "tb", "b3", "nb", "b100"]); print("\nсочетаний", len(T), "плюс 25:", (T.a > 0).mean().round(2), "26:", (T.b > 0).mean().round(2), "корр", T.a.corr(T.b).round(2), "| из плюсовых 25 плюс в 26:", (T[T.a > 0].b > 0).mean().round(2)); T["m"] = T[["ta", "tb"]].min(axis=1); T.to_csv("/tmp/early.csv", index=False)
pd.set_option("display.width", 250, "display.max_colwidth", 110); print("лучшие по 2025"); print(T.sort_values("ta", ascending=False).drop_duplicates("усл").head(14).round(2).to_string(index=False)); print("лучшие в обоих"); print(T.sort_values("m", ascending=False).drop_duplicates("усл").head(20).round(2).to_string(index=False)); print("чаще всего +100%:"); print(T.assign(q=T[["a100", "b100"]].min(axis=1)).sort_values("q", ascending=False).drop_duplicates("усл").head(12).round(2).to_string(index=False))
