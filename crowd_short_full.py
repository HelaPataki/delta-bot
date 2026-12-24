"""Толпа в шортах + недавний огромный объём → лонг: соседние настройки и место в слотах со сложным %."""
import io, contextlib, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
with contextlib.redirect_stdout(io.StringIO()): exec(open("crowd_short_an.py").read().split('liq = x.q20')[0])
liq = x.q20 >= 1
def L(nm, z, c=c): y = nd(z.sort_values("t"), c); print(f"{nm:34s} {st(y[y.y<=2024], c)} | {st(y[y.y>=2025], c)} | " + " ".join(f"{k%100}:{g[c].mean():+.1f}({len(g)})" for k, g in y.groupby("y")), flush=True)
xx = x; ndd = nd; cc = c; HH = H; lq = liq
s_ = open("l3_trail_compound.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("def cut(")])
def add(x, y, z, k, mx, cap=None, ex=cc):
    K["кс"] = k; MAXS["кс"] = mx; PR["кс"] = 5.6; q = z[z.y == y].dropna(subset=[ex]); r = q[ex] + .1
    if cap: r = r.where(r.rank(ascending=False) > cap, np.minimum(r, 20))
    return pd.concat([x, pd.DataFrame({"стратегия": "кс", "монета": q.s, "вход": q.t.astype("int64"), "выход": (q.t + q["дн " + ex] * 86400000).astype("int64"), "r": r})]).reset_index(drop=True)
BASE = {}
def res(nm, f, sl=.5, n=600):
    o = []
    for y in (2025, 2026):
        Z = f(two(XX[y].copy(), TR, TR), y)[["стратегия", "монета", "вход", "выход", "r"]].reset_index(drop=True); R = [sim(Z, i, .15, sl) for i in range(n)]; e = np.array([r[:2] for r in R]); b = BASE.setdefault((y, sl), e[:, 0])
        o.append(f"{y}: средний {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} худш {e[:,0].min():5,.0f} просадка {np.median(e[:,1]):.0f}/{e[:,1].max():.0f}% лучше {(e[:,0]>b).mean():.0%}")
    print(f"−{sl}% {nm:44s} " + " | ".join(o), flush=True)
S0 = xx[lq & (xx.xm10 >= 10) & (xx.ls < .5)]

import inspect
src = open("combo_final_sim.py").read(); a = src.index("def sim("); b = src.index("def months("); src = src[a:b].replace("        if k == 1 and u + k > 4", "        if s == 'кс' and u + k > 4 - RSV + 1e-9: continue\n        if k == 1 and u + k > 4"); assert "RSV" in src; exec(src)
RSV = 0
bd = pd.read_csv("results/big_day/body_events.csv.gz"); bd = bd[(bd["край"] == -1) & (bd["вход"] == "по") & (bd.x >= 10) & (bd["об день"] >= 3) & (bd.ls < .5)]; ky = set(zip(bd.s, bd.t)); S1 = xx[[(a_, b_) in ky for a_, b_ in zip(xx.s, xx.t)]]

N = 1000
for sl in (.5, 1.):
    res("бот сейчас", lambda x, y: x, sl, N)
    for k, mx in ((.5, 2), (1, 1), (1, 2)): res(f"слот {k}, до {mx}", lambda x, y: add(x, y, S1, k, mx), sl, N)
    if sl == .5:
        for k in (.5, 1): res(f"слот {k}, до 2, 5 лучших срезаны до +20%", lambda x, y: add(x, y, S1, k, 2, 5), sl, N)
