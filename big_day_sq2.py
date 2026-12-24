"""Сквиз после огромной дневной свечи: без повторов монеты, контроль (та же толпа без пробоя вверх), место в слотах со сложным %."""
import io, contextlib, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
with contextlib.redirect_stdout(io.StringIO()): exec(open("big_day_sq.py").read().split('for nm, z, ex in')[0])
def nodup(z, c):
    o = []; last = {}
    for r in z.sort_values("t").itertuples():
        if r.t >= last.get(r.s, 0): o.append(r.Index); h = getattr(r, "_h"); last[r.s] = r.t + (h if h == h else 14) * 86400000
    return z.loc[o]
c = "с15 тп 14д"; hc = "в с15 тп 14д"
for lab, z in (("A L/S<0,8", A()), ("A L/S<0,5", A(hi=.5)), ("A L/S<0,5 ×8", A(8, 3, .5)), ("A L/S<0,5 ×17", A(17, 3, .5)), ("A L/S<0,6", A(hi=.6))):
    y = nodup(z.assign(_h=z[hc]).rename(columns={"_h": "h_"}).rename(columns={"h_": "_h"}) if False else z.assign(_hh=z[hc]), c) if False else None
    q = z.sort_values("t"); keep = []; last = {}
    for i, s, t, h in zip(q.index, q.s, q.t, q[hc].fillna(14)):
        if t >= last.get(s, 0): keep.append(i); last[s] = t + h * 86400000
    y = z.loc[keep]; print(f"{lab:16s} без повторов: монет {y.s.nunique()} {st(y[y.y<=2024][c], y.d)} | {st(y[y.y>=2025][c], y.d)} | по годам", {k: f"{g[c].mean():+.1f} ({len(g)})" for k, g in y.groupby("y")})
    if lab == "A L/S<0,5": print("   лучшие", y.nlargest(8, c)[["s", "m", c]].round(0).values.tolist()); [print("   ", e, st(y[y.y<=2024][e], y.d), "|", st(y[y.y>=2025][e], y.d)) for e in ("с10 тп 14д", "с20 тп 14д", "с30 тп 14д", "с10 т20 7д", "с15 т30 14д", "с20 т30 14д", "с15 т0 14д")]
print("контроль: лонг при L/S<0,5 после закрытия НИЖЕ тела", *(st(g[c], g.d) for g in (lambda z: (z[z.y <= 2024], z[z.y >= 2025]))(m[(m["край"] == 1) & (m["вход"] == "против") & (m.x >= 10) & (m.ls < .5)])), sep=" | ")
# слоты
AA = A; mm = m; s_ = open("l3_trail_compound.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("def cut(")])
def add(x, y, z, k, mx, pr): 
    K["кс"] = k; MAXS["кс"] = mx; PR["кс"] = pr; q = z[z.y == y].dropna(subset=[c]); n = pd.DataFrame({"стратегия": "кс", "монета": q.s, "вход": q.t.astype("int64"), "выход": (q.t + q[hc] * 86400000).astype("int64"), "r": q[c] + .1}); return pd.concat([x, n]).reset_index(drop=True)
def res(nm, f, sl=.5, n=1000):
    o = []
    for y in (2025, 2026):
        Z = f(two(XX[y].copy(), TR, TR), y)[["стратегия", "монета", "вход", "выход", "r"]].reset_index(drop=True); R = [sim(Z, i, .15, sl) for i in range(n)]; e = np.array([r[:2] for r in R]); BASE.setdefault((y, sl), e[:, 0]); b = BASE[y, sl]
        o.append(f"{y}: средний {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} худш {e[:,0].min():5,.0f} просадка {np.median(e[:,1]):.0f}/{e[:,1].max():.0f}% лучше {(e[:,0]>b[:n]).mean():.0%}")
    print(f"−{sl}% {nm:40s} " + " | ".join(o), flush=True)
BASE = {}; m = mm; SQ = lambda hi: AA(hi=hi)
for sl in (.5, 1.):
    res("бот сейчас", lambda x, y: x, sl)
    low = mm[(mm["край"] == 1) & (mm["вход"] == "против") & (mm.x >= 10) & (mm.ls < .5)]
    if sl == .5: res("+ сквиз L/S<0,5 и вверх, и вниз", lambda x, y: add(x, y, pd.concat([SQ(.5), low]).drop_duplicates(["s", "t"]), .5, 2, 5.6), sl)
    for hi in (.5, .8):
        for k, mx, pr in ((.5, 2, 5.6), (.5, 4, 5.6), (1, 2, 5.6), (.5, 2, 3.2)):
            if sl == 1. and (k, mx, pr) != (.5, 2, 5.6): continue
            res(f"+ сквиз L/S<{hi}, слот {k}, до {mx}, пр {pr}", lambda x, y: add(x, y, SQ(hi), k, mx, pr), sl)
