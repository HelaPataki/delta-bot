"""Сложить следы (покупки 30д, OI/капа, были рывки, толпа меньше в лонгах) и входить каждый день без знания будущего; сделки с фандингом; вершина без 10.10."""
import numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore")
s_ = open("mm_trace2.py").read(); s_ = s_[:s_.index("R = []\nfor s, g")]; import io, contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(s_)
BAD = {"2025-10-08", "2025-10-09", "2025-10-10", "2025-10-11"}
V["y"] = pd.to_datetime(V.t, unit="ms").dt.year; Q = V[(V.y >= 2025) & ~pd.to_datetime(V.t, unit="ms").dt.strftime("%Y-%m-%d").isin(BAD)].dropna(subset=["чистые покупки 30д % оборота", "OI/капа %", "толпа L/S"]).copy()
E = {}
for s, g in d.groupby("s", sort=False):
    o, h, l, c = (g[x].to_numpy(float) for x in "ohlc"); f = np.nan_to_num(g.f.to_numpy(float)); E[s] = (dict(zip(g.t, range(len(g)))), o, h, l, c, f)
def tr(s, t, n, st, tp=None, act=.2, cb=.15):
    ix, o, h, l, c, f = E[s]; i = ix[t]
    if i + 1 + n >= len(o): return np.nan
    e = o[i + 1]; pk, fu = e, 0
    for j in range(i + 1, i + 1 + n):
        sp = max(e * (1 - st), pk * (1 - cb) if pk >= e * (1 + act) else 0)
        if l[j] <= sp: return (min(sp, o[j]) / e - 1) * 100 - fu - .3
        fu += f[j]; pk = max(pk, h[j])
    return (c[i + n] / e - 1) * 100 - fu - .3
q25 = Q[Q.y == 2025]; B, O, K = "чистые покупки 30д % оборота", "OI/капа %", "рывков +25% за 90д"; hi = lambda f, p: Q[f] >= q25[f].quantile(p)
C = {"все": Q[B] > -999, "покупки верх 20%": hi(B, .8), "покупки верх 10%": hi(B, .9), "OI/капа верх 20%": hi(O, .8), "рывки ≥2": Q[K] >= 2, "покупки20 + OI20": hi(B, .8) & hi(O, .8), "покупки20 + рывки": hi(B, .8) & (Q[K] >= 2), "покупки20 + OI20 + рывки": hi(B, .8) & hi(O, .8) & (Q[K] >= 2), "… + толпа<1.6": hi(B, .8) & hi(O, .8) & (Q[K] >= 2) & (Q["толпа L/S"] < 1.6), "покупки20+OI20 у дна (<25% от мин60)": hi(B, .8) & hi(O, .8) & (Q["к мин 60д %"] < 25), "покупки20+OI20+рывки у дна": hi(B, .8) & hi(O, .8) & (Q[K] >= 2) & (Q["к мин 60д %"] < 25), "покупки10+OI10": hi(B, .9) & hi(O, .9), "контроль: OI20+рывки, продажи (низ 20%)": hi(O, .8) & (Q[K] >= 2) & (Q[B] <= q25[B].quantile(.2))}
print("пороги", q25[B].quantile([.8, .9]).round(2).tolist(), q25[O].quantile([.8, .9]).round(1).tolist())
for n, w in C.items():
    x = Q[w].copy(); x = x.sort_values(["s", "t"]); keep = []; last = {}
    for a in x[["s", "t"]].itertuples(index=False):
        k = a.t - last.get(a.s, -1e18) >= 14 * 864e5; keep.append(k); last[a.s] = a.t if k else last.get(a.s, -1e18)
    x = x[keep]; o = []
    for y in (2025, 2026):
        z = x[x.y == y].copy()
        for nm, a in (("с15", (14, .15)), ("с25", (14, .25))): z[nm] = [tr(s, t, *a) for s, t in zip(z.s, z.t)]
        se = lambda k: ((z[k] - z[k].mean()).groupby(z.t // (7 * 864 * 10**5)).sum() ** 2).sum() ** .5 / max(z[k].count(), 1)
        o.append(f"{y}: n{len(z):5d} +50 {(z.m14>=.5).mean():5.1%} +100 {(z.m14>=1).mean():5.1%} +200 {(z.m14>=2).mean():5.1%} −30 {(z['мин14']<=-.3).mean():4.0%} | с15 {z['с15'].mean():+.2f}±{se('с15'):.2f} с25 {z['с25'].mean():+.2f}±{se('с25'):.2f}")
    print(f"{n:42}", " || ".join(o))
print("\nГде монстры были перед стартом: доля 200%+, у которых за день до минимума было условие"); 
for y in (2025, 2026): a = P[(P["класс"] == "200%+") & (P.y == y)]; b = P[(P["класс"] == "50–100%") & (P.y == y)]; print(y, *(f"{nm}: {((z[B] >= q25[B].quantile(.8)) & (z[O] >= q25[O].quantile(.8))).mean():.0%}" for nm, z in (("200%+", a), ("50–100", b), ("любой день", Q[Q.y == y]))))
