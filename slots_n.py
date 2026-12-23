"""Сколько слотов выгоднее: депозит делится на N частей (×2, залог всего не больше депозита). Сигналы/выходы/веса как в бою 23.12. 2025 и 2026, −0,5% на сделку, пропуски 15%, 1000 прогонов."""
import io, contextlib, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()): exec(open("combo_final_sim.py").read().split("cut = X[")[0])
def simN(Z, seed, N=4, drop=.15, slip=.5, W=None, md=None, mn=1.):
    W = W or K; g = np.random.default_rng(seed); Y = Z[g.random(len(Z)) > drop] if drop else Z; Y = Y.assign(z=g.random(len(Y)), p=Y["стратегия"].map(PR)).sort_values(["вход", "p", "z"]); eq = pk = 100.; dd = 0.; op = []; nt = sk = 0
    def close(t):
        nonlocal eq, pk, dd
        for o in sorted(o for o in op if o[0] <= t): eq += o[2] * 2 * (o[1] - slip) / 100; op.remove(o); pk = max(pk, eq); dd = max(dd, 1 - eq / pk)
    for v in Y.itertuples(index=False):
        close(v.вход); s = v.стратегия; k = W.get(s, 1.); u = sum(o[5] for o in op)
        if v.монета in [o[3] for o in op] or (s in MAXS and sum(o[4] == s for o in op) >= (md or MAXS[s])) or (s == "новости" and sum(o[5] for o in op if o[4] == s) + k > mn + 1e-9): continue
        if k == 1 and u + k > N + 1e-9 and N - u >= .5 - 1e-9: k = N - u
        m = min((eq - 10) / N * k, eq - sum(o[2] for o in op) - 10.3)
        if u + k > N + 1e-9 or m < 2.5: sk += 1; continue
        op.append((v.выход, v.r, m, v.монета, s, k)); nt += 1
    close(10 ** 16); return eq, dd * 100, nt, sk
XX = {y: pd.read_csv(f"results/combo_final{y}_trades.csv") for y in (2025, 2026)}; H1 = {y: x for y, x in XX.items()}
V = [(f"{N} слотов", dict(N=N)) for N in (2, 3, 4, 5, 6, 7, 8, 10)] + [("6 слотов, делистинг целый и до 3", dict(N=6, W={**K, "делистинг": 1.}, md=3)), ("6 слотов, делистинг целый, новости 0.5 до 4", dict(N=6, W={**K, "делистинг": 1., "новости": .5}, md=3, mn=2.)), ("5 слотов, делистинг 0.75", dict(N=5, W={**K, "делистинг": .75})), ("8: делистинг целый, новости 0.5, L3 0.5", dict(N=8, W={**K, "делистинг": 1., "новости": .5}, md=4, mn=2.))]
for nm, sl in (("−0,5% на сделку", .5), ("−1% на сделку", 1.)):
    print(f"\n=== {nm}: медиана / 5% / худший / просадка (95% худшая) / взято / пропущено без места")
    for lab, kw in V:
        o = []
        for y in (2025, 2026): R = np.array([simN(XX[y], i, slip=sl, **kw) for i in range(1000 if sl == .5 else 400)]); o.append(f"{y}: {np.median(R[:,0]):6,.0f} {np.percentile(R[:,0],5):6,.0f} {R[:,0].min():5,.0f} {np.median(R[:,1]):3.0f}% ({np.percentile(R[:,1],95):.0f}%) {np.median(R[:,2]):.0f}/{np.median(R[:,3]):.0f}")
        print(f"{lab:45s} " + "  |  ".join(o))
print("\nсредняя прибыль и разброс сделки:"); print(pd.concat(XX.values()).groupby("стратегия").r.agg(["size", "mean", "std"]).round(1).to_string())
