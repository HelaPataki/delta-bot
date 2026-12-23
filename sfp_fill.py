"""Ложный пробой как «заполнитель»: берёт только пустые слоты и уступает место (закрывается по рынку), когда приходит сигнал сильнее. 2025 и 2026, пропуски 15%, −0,5% на сделку."""
import io, contextlib, sys, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()): exec(open("combo_final_sim.py").read().split("cut = X[")[0])
import sfp_exit as Q
H = 3600000; O_, C_ = Q.P0[:, 12:, 0], Q.P0[:, 12:, 3]; FF = Q.F0[:, 12:]; T0 = Q.S.t.to_numpy()
def cand(M, **kw):
    r, s0, dd = Q.run(**kw); i = np.flatnonzero(M & np.isfinite(r)); return pd.DataFrame({"стратегия": "тa", "монета": Q.S.s.to_numpy()[i], "вход": T0[i], "выход": (T0[i] + dd[i] * 24 * H).astype("int64"), "r": r[i] + .3, "id": i})
def sim4(Z, seed, drop=.15, slip=.5, w=.25, mx=4, evict=True, skipL3=False):
    g = np.random.default_rng(seed); Y = Z[g.random(len(Z)) > drop]; Y = Y.assign(z=g.random(len(Y)), p=Y["стратегия"].map(PR)).sort_values(["вход", "p", "z"]); eq = pk = 100.; dd = 0.; op = []; ta = [0., 0, 0]; oc = 0.; last = None
    def fin(p, r): 
        nonlocal eq, pk, dd
        q = p[2] * 2 * (r - slip) / 100; eq += q; pk = max(pk, eq); dd = max(dd, 1 - eq / pk)
        if p[4] == "тa": ta[0] += q; ta[1] += 1
    def close(t):
        for p in sorted((p for p in op if p[0] <= t), key=lambda p: p[0]): op.remove(p); fin(p, p[1])
    for v in Y.itertuples(index=False):
        close(v.вход); s = v.стратегия; k = w if s == "тa" else K.get(s, 1.); u = sum(p[5] for p in op); oc += u; free = eq - sum(p[2] for p in op) - 10.3
        if s == "тa":
            if v.монета in [p[3] for p in op] or sum(p[4] == "тa" for p in op) >= mx or u + k > 4 + 1e-9: continue
        else:
            same = [p for p in op if p[3] == v.монета]
            if any(p[4] != "тa" for p in same): continue
            if (s in MAXS and sum(p[4] == s for p in op) >= MAXS[s]) or (s == "новости" and sum(p[5] for p in op if p[4] == s) + k > 1 + 1e-9): continue
            T = [p for p in op if p[4] == "тa"]; need = lambda: sum(p[5] for p in op) + k > 4 + 1e-9 or (eq - 10) / 4 * k > eq - sum(p[2] for p in op) - 10.3
            if evict:
                for p in sorted(T, key=lambda p: p[6]):                       # сначала самые старые
                    if not need() and p not in same: continue
                    j = int((v.вход - T0[p[7]]) // H); 
                    if j < 1: continue
                    e = O_[p[7], 0]; op.remove(p); fin(p, (1 - C_[p[7], min(j - 1, 335)] / e) * 100 + FF[p[7], min(j, 335)] - FF[p[7], 0]); ta[2] += 1
            elif same: continue
            u = sum(p[5] for p in op)
            if k == 1 and u + k > 4 + 1e-9 and 4 - u >= .5 - 1e-9: k = 4 - u
        m = min((eq - 10) / 4 * k, eq - sum(p[2] for p in op) - 10.3)
        if u + k > 4 + 1e-9 or m < 2.5: continue
        op.append([v.выход, v.r, m, v.монета, s, k, v.вход, getattr(v, "id", -1) if s == "тa" else -1])
    close(10 ** 16); return eq, dd * 100, ta[0], ta[1], ta[2], oc / len(Y)
PR["тa"] = 9; yy = Q.S.y.to_numpy(); ex0 = dict(sl=10, tk=20, days=14); ex1 = dict(sl=10, tk=20, days=14, be=12); ex2 = dict(sl=10, tk=10, days=7); ex3 = dict(sl=10, tk=5, days=7)
for y in (2025, 2026):
    X = pd.read_csv(f"results/combo_final{y}_trades.csv").assign(id=-1); a, b = Q.B & (yy == y), yy == y; noL3 = X[X["стратегия"] != "L3"]
    V = [("бот сейчас", X, {})] + [(f"заполнитель {n} вес {w}×{m}{'' if ev else ' без уступки'}", pd.concat([X, cand(a, **e)]), dict(w=w, mx=m, evict=ev)) for n, e, w, m, ev in (("10/20/14", ex0, .25, 4, False), ("10/20/14", ex0, .25, 4, True), ("10/20/14", ex0, .5, 2, True), ("10/20/14", ex0, .5, 4, True), ("БУ12", ex1, .25, 4, True), ("10/10/7", ex2, .25, 4, True), ("10/5/7", ex3, .25, 4, True))]
    V += [("заполнитель, любой BTC .25×4", pd.concat([X, cand(b, **ex0)]), dict(w=.25, mx=4)), ("без обычного L3", noL3, {}), ("вместо обычного L3, .25×4 с уступкой", pd.concat([noL3, cand(a, **ex0)]), dict(w=.25, mx=4)), ("вместо обычного L3, .5×2 с уступкой", pd.concat([noL3, cand(a, **ex0)]), dict(w=.5, mx=2)), ("вместо обычного L3, .5×4 с уступкой", pd.concat([noL3, cand(a, **ex0)]), dict(w=.5, mx=4))]
    print(f"\n== {y} (сигналов {a.sum()} / {b.sum()})  медиана / 5% / просадка | вклад, сделок, вытеснено | занято слотов")
    base = None
    for nm, Z, kw in V:
        R = np.array([sim4(Z, i, **kw) for i in range(400)]); m = np.median(R, axis=0); print(f"{nm:48s} {m[0]:7,.0f} {np.percentile(R[:, 0], 5):6,.0f} {m[1]:3.0f}% | {m[2]:6,.0f} {m[3]:4.0f} {m[4]:4.0f} | {m[5]:.2f}")
