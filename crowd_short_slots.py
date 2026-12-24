"""Толпа в шортах + недавний огромный объём → лонг: соседние настройки и место в слотах со сложным %."""
import io, contextlib, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
with contextlib.redirect_stdout(io.StringIO()): exec(open("crowd_short_an.py").read().split('liq = x.q20')[0])
liq = x.q20 >= 1
def L(nm, z, c=c): y = nd(z.sort_values("t"), c); print(f"{nm:34s} {st(y[y.y<=2024], c)} | {st(y[y.y>=2025], c)} | " + " ".join(f"{k%100}:{g[c].mean():+.1f}({len(g)})" for k, g in y.groupby("y")), flush=True)
for X in (5, 8, 10, 13, 17, 25):
    for q in (.4, .45, .5, .55, .6, .7): L(f"×{X}, L/S<{q}", x[liq & (x.xm10 >= X) & (x.ls < q)])
y = nd(x[liq & (x.xm10 >= 10) & (x.ls < .5)]); y["m"] = pd.to_datetime(y.t, unit="ms").dt.strftime("%y%m"); print("монет", y.s.nunique(), "по месяцам", y[y.y >= 2025].groupby("m")[c].agg(["mean", "size"]).round(1).T.to_string()); print("лучшие", y[y.y >= 2025].nlargest(8, c)[["s", "m", c]].round(0).values.tolist())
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
res("бот сейчас", lambda x, y: x)
res("+ толпа<0,5 и был ×10, полслота, до 2", lambda x, y: add(x, y, S0, .5, 2))
res("   то же, 10 лучших срезаны до +20%", lambda x, y: add(x, y, S0, .5, 2, 10))
res("   до 3 сразу", lambda x, y: add(x, y, S0, .5, 3)); res("   четверть слота, до 4", lambda x, y: add(x, y, S0, .25, 4)); res("   стоп 20", lambda x, y: add(x, y, S0, .5, 2, None, "с20 тп"))
res("   + объём дня ≥×3", lambda x, y: add(x, y, S0[S0.x >= 3], .5, 2)); res("   порог 0,45", lambda x, y: add(x, y, S0[S0.ls < .45], .5, 2)); res("   порог 0,6", lambda x, y: add(x, y, xx[lq & (xx.xm10 >= 10) & (xx.ls < .6)], .5, 2)); res("   без условия объёма", lambda x, y: add(x, y, xx[lq & (xx.ls < .5)], .5, 2))
res("бот сейчас", lambda x, y: x, 1.); res("+ толпа<0,5 и был ×10, полслота, до 2", lambda x, y: add(x, y, S0, .5, 2), 1.)
