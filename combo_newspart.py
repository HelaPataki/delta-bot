"""Новостной шорт в связке: если целого слота нет — брать сделку остатком слота (22.12.2026). База — combo_live22.py. 500 порядков.
«прополка» — в каждом прогоне случайно выброшены 15% сделок: проверка, что вывод не держится на паре удачных сделок."""
import numpy as np, pandas as pd
DOC2 = __doc__
exec(open("combo_live22.py").read().split('L = [DOC, ""]')[0])


def sim3(A, seed, cap=99, leave=0.0, slip=0.5, drop=0.0, size=None, part=0.0):
    rng = np.random.default_rng(seed); X = A
    if drop: X = X[rng.random(len(X)) > drop]
    if cap == 0: X = X[X["стратегия"] != "новости"]
    X = X.assign(z=rng.random(len(X)), p=X["стратегия"].map(PR)).sort_values(["вход", "p", "z"]); eq = pk = 100.; dd = 0.; op = []; sk = {}
    kk = dict(K); kk.update(size or {})
    def close(t):
        nonlocal eq, pk, dd
        for o in sorted([o for o in op if o[0] <= t]):
            eq += o[2] * 2 * (o[1] - slip) / 100; op.remove(o); pk = max(pk, eq); dd = max(dd, 1 - eq / pk)
    for v in X.itertuples(index=False):
        close(v.вход); k = kk.get(v.стратегия, 1.); u = sum(o[5] for o in op); s = v.стратегия
        if v.монета in [o[3] for o in op] or (s in MAXS and sum(o[4] == s for o in op) >= MAXS[s]): continue
        if s == "новости" and (sum(o[5] for o in op if o[4] == s) + k > cap + 1e-9 or u + k > 4 - leave + 1e-9): continue
        if part and s != "новости" and u + k > 4 + 1e-9 and 4 - u >= part * k - 1e-9: k = 4 - u      # берём остатком слота
        m = min((eq - 10) / 4 * k, eq - sum(o[2] for o in op) - 10.3)
        if u + k > 4 + 1e-9 or m < 2:
            if s != "новости": sk[s] = sk.get(s, 0) + 1
            continue
        op.append((v.выход, v.r, m, v.монета, s, k))
    close(10 ** 16); return eq, dd * 100, sum(sk.values())


V = [("без новостей", dict(cap=0)), ("без новостей + остаток ≥ 0,5", dict(cap=0, part=.5)), ("сейчас", {}), ("остаток ≥ 0,25", dict(part=.25)), ("остаток ≥ 0,5", dict(part=.5)), ("остаток ≥ 0,75", dict(part=.75)),
     ("новости ≤ 1 слота, остаток ≥ 0,25", dict(cap=1, part=.25)), ("новости ≤ 1 слота, остаток ≥ 0,5", dict(cap=1, part=.5)), ("новости ≤ 0,5 слота, остаток ≥ 0,5", dict(cap=.5, part=.5)), ("новости ≤ 0,25 слота, остаток ≥ 0,5", dict(cap=.25, part=.5))]
L = [DOC2, "", "Везде −0,5% проскальзывания на сделку.", ""]
for y in (2025, 2026):
    A = year(y); L += [f"## {y}", "", "| новости | медиана $ | худший | просадка | худшая | пропущено чужих | прополка: медиана | просадка | лучше «без новостей», % прогонов |", "|---|---|---|---|---|---|---|---|---|"]; b = None
    for nm, kw in V:
        R = np.array([sim3(A, s, **kw) for s in range(500)]); P = np.array([sim3(A, s, drop=.15, **kw) for s in range(500)])
        if b is None: b = P[:, 0]
        L.append(f"| {nm} | {np.median(R[:, 0]):,.0f} | {R[:, 0].min():,.0f} | {np.median(R[:, 1]):.0f}% | {R[:, 1].max():.0f}% | {np.median(R[:, 2]):.0f} | {np.median(P[:, 0]):,.0f} | {np.median(P[:, 1]):.0f}% | {(P[:, 0] > b).mean() * 100:.0f} |")
    L.append("")
open("results/combo_newspart_summary.md", "w").write("\n".join(L)); print("\n".join(L))
