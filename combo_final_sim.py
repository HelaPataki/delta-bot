"""2026 как бот сейчас (23.12.2026): $100, ×2, сделки из results/combo_final2026_trades.csv. −0,5% проскальзывания; ⚡ 1 слот, L3 0,5; новости ≤ 1 слота; остаток ≥ 0,5.
«все сделки» — меняется только порядок одновременных сигналов; «пропуски» — в каждом прогоне случайно выброшены 15% сделок. По 1000 прогонов."""
import numpy as np, pandas as pd
X = pd.read_csv("results/combo_final2026_trades.csv"); K = {"новости": .25, "делистинг": .5, "L3": .5}; PR0 = None
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(open("combo_newspart.py").read().split('V = [("без')[0])
PR["L3f"] = 0; PR["L3"] = 3.5; K = {"новости": .25, "делистинг": .5, "L3": .5}; print("приоритеты", PR, "макс", MAXS)
def sim(Z, seed, drop=0., slip=.5):
    g = np.random.default_rng(seed); Y = Z[g.random(len(Z)) > drop] if drop else Z
    Y = Y.assign(z=g.random(len(Y)), p=Y["стратегия"].map(PR)).sort_values(["вход", "p", "z"]); eq = pk = 100.; dd = 0.; op = []; path = []; mn = 100.
    def close(t):
        nonlocal eq, pk, dd, mn
        for o in sorted(o for o in op if o[0] <= t):
            q = o[2] * 2 * (o[1] - slip) / 100; eq += q; op.remove(o); pk = max(pk, eq); dd = max(dd, 1 - eq / pk); mn = min(mn, eq); path.append((o[0], eq, q, o[4]))
    for v in Y.itertuples(index=False):
        close(v.вход); s = v.стратегия; k = K.get(s, 1.); u = sum(o[5] for o in op)
        if v.монета in [o[3] for o in op] or (s in MAXS and sum(o[4] == s for o in op) >= MAXS[s]) or (s == "новости" and sum(o[5] for o in op if o[4] == s) + k > 1 + 1e-9): continue
        if k == 1 and u + k > 4 + 1e-9 and 4 - u >= .5 - 1e-9: k = 4 - u                              # остаток — только целым сделкам, как в trader.py
        m = min((eq - 10) / 4 * k, eq - sum(o[2] for o in op) - 10.3)
        if u + k > 4 + 1e-9 or m < 2.5: continue
        op.append((v.выход, v.r, m, v.монета, s, k))
    close(10 ** 16); return eq, dd * 100, mn, path
def months(p):
    d = pd.DataFrame(p, columns=["t", "eq", "g", "s"]); d["m"] = pd.to_datetime(d.t, unit="ms").dt.strftime("%Y-%m"); d.loc[d.m > "2026-12", "m"] = "2026-12"; q = d.groupby("m").eq.last().reindex([f"2026-{i:02d}" for i in range(1, 13)]).ffill(); a = [100.] + list(q[:-1]); return "\n".join(f"{m} ${v:,.0f} {(v / b - 1) * 100:+.0f}%" for (m, v), b in zip(q.items(), a)) + f"\nсделок {len(d)}; вклад {d.groupby('s').g.sum().round().sort_values().to_dict()}"
cut = X[X["вход"] < pd.Timestamp("2026-11-05").value // 10**6]
for nm, Z, dr, sl in (("все сделки", X, 0, .5), ("пропуски 15%", X, .15, .5), ("пропуски 15%, до 5 ноября", cut, .15, .5), ("пропуски 15%, −1%", X, .15, 1.), ("пропуски 30%", X, .3, .5)):
    R = [sim(Z, i, dr, sl) for i in range(1000)]; e = np.array([r[0] for r in R]); o = np.argsort(e); d = [r[1] for r in R]
    print(f"\n### {nm}: медиана {np.median(e):,.0f}, 5% {np.percentile(e, 5):,.0f}, худший {e.min():,.0f}, просадка мед {np.median(d):.0f}% худшая {max(d):.0f}% у худшего {R[o[0]][1]:.0f}%, минимум депозита у худшего {R[o[0]][2]:.0f}")
    if nm in ("все сделки", "пропуски 15%"): print("ХУДШИЙ\n" + months(R[o[0]][3])); print("СРЕДНИЙ\n" + months(R[o[500]][3]))
