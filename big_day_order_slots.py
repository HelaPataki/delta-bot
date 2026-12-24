import io, contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(open("big_day_order_both.py").read().split('for X in (10, 17, 25, 40):')[0])
fx = x; fnd = nd; q = fx[fx.x >= 17]; Zb = fnd(q[both(q)], 7)
s_ = open("crowd_short_rsv.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index('RSV = 0; res(')])
bd = pd.read_csv("results/big_day/body_events.csv.gz"); bd = bd[(bd["край"] == -1) & (bd["вход"] == "по") & (bd.x >= 10) & (bd["об день"] >= 3) & (bd.ls < .5)]; ky = set(zip(bd.s, bd.t)); S1 = xx[[(a_, b_) in ky for a_, b_ in zip(xx.s, xx.t)]]
def add2(x, y, z, k, mx, ex, pr=5.7):
    K["ор"] = k; MAXS["ор"] = mx; PR["ор"] = pr; g = z[z.y == y].dropna(subset=[ex]); return pd.concat([x, pd.DataFrame({"стратегия": "ор", "монета": g.s, "вход": g.t.astype("int64"), "выход": (g.t + 7 * 86400000).astype("int64"), "r": g[ex] + .1})]).reset_index(drop=True)
src = src.replace("s == 'кс' and", "s == 'ор' and"); exec(src); RSV = 0; now = lambda x, y: add(x, y, S1, .5, 2)
res("бот сейчас (со сквизом)", now)
for nm, z in (("все", Zb), ("только шорты", Zb[Zb["напр"] < 0])):
    for ex, k, mx, RSV in (("с30 т10 7д", .5, 2, 0), ("с30 т20 7д", .5, 2, 0), ("с30 т20 7д", .25, 4, 0), ("с30 т20 7д", .5, 2, 1.5), ("с10 т10 7д", .25, 4, 0)): res(f"+ ордер/фильтры, {nm}, {ex}, слот {k}, до {mx}, запас {RSV}", lambda x, y: add2(now(x, y), y, z, k, mx, ex))
