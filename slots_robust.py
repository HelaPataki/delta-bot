"""Расклад «6 слотов, делистинг крупнее» на прочность: соседи, делистинг до 2 сразу, выкупы мимо стопа (−50% цены = весь залог), полугодия. Парные прогоны (одинаковые пропуски)."""
exec(open("slots_n.py").read().split("V = [(f")[0])
def shock(Z, seed, n):
    if not n: return Z
    g = np.random.default_rng(10_000 + seed); i = np.flatnonzero((Z["стратегия"] == "делистинг").to_numpy()); r = Z.r.to_numpy().copy(); r[g.choice(i, min(n, len(i)), replace=False)] = -50.; return Z.assign(r=r)
def cfg(N, d, md, n, mn): return dict(N=N, W={**K, "делистинг": d, "новости": n}, md=md, mn=mn)
C = {"СЕЙЧАС 4 | дел 0.5×2 | нов 0.25×4": cfg(4, .5, 2, .25, 1.)}
for N, d, md, n, mn in ((6, 1, 3, .5, 2), (6, 1, 2, .5, 2), (6, .75, 2, .5, 2), (6, .75, 3, .5, 2), (6, 1, 2, .25, 1), (5, 1, 2, .25, 1), (5, .75, 2, .25, 1), (5, 1, 2, .5, 1.5), (5, .75, 2, .5, 1.5), (5, .75, 2, .5, 2), (7, 1, 3, .5, 2), (7, 1, 2, .5, 2), (4, .75, 2, .25, 1), (4, .5, 2, .5, 1.), (4, .75, 2, .5, 1.)): C[f"{N} | дел {d}×{md} | нов {n}×{int(mn / n)}"] = cfg(N, d, md, n, mn)
cut = {y: pd.Timestamp(f"{y}-07-01").value // 10**6 for y in XX}; runs = 400; ref = {}
for t_, sh in (("обычный", 0), ("+2 выкупа мимо стопа в делистинге", 2), ("+4 выкупа", 4)):
    print(f"\n=== {t_}: медиана / 5% / просадка / лучше нынешнего в % прогонов")
    for nm, kw in C.items():
        if sh and not (nm.startswith("СЕЙЧАС") or nm in ("6 | дел 1×3 | нов 0.5×4", "6 | дел 1×2 | нов 0.5×4", "6 | дел 0.75×2 | нов 0.5×4", "5 | дел 0.75×2 | нов 0.5×3", "5 | дел 1×2 | нов 0.5×3")): continue
        o = []; pr = []
        for y in (2025, 2026):
            R = np.array([simN(shock(XX[y], i, sh), i, **kw)[:2] for i in range(runs)]); ref.setdefault((sh, y), R[:, 0]); o.append(f"{y}: {np.median(R[:,0]):6,.0f} {np.percentile(R[:,0],5):6,.0f} {np.median(R[:,1]):3.0f}% {(R[:,0] > ref[sh, y]).mean() * 100:3.0f}%")
        if not sh:
            for y in (2025, 2026):
                for h in (0, 1): Z = XX[y][(XX[y]["вход"] >= cut[y]) == bool(h)]; pr.append(np.median([simN(Z, i, **kw)[0] for i in range(120)]))
        print(f"{nm:38s} " + " | ".join(o) + ("" if sh else "  полугодия ×: " + " ".join(f"{p / 100:.1f}" for p in pr)))
D = pd.concat(XX.values()); D = D[D["стратегия"] == "делистинг"].sort_values("вход"); print("\nделистинг: стопов", (D.r < -24).sum(), "из", len(D), "| пачки (вход в один час):", D.groupby(D["вход"] // H).size().value_counts().to_dict(), "| худшая пачка из 3+:", round(min([g.r.mean() for _, g in D.groupby(D["вход"] // (24 * H)) if len(g) >= 3], default=0), 1))
