import copy, sys, numpy as np, review as R
N, NOW = R.N, R.NOW; ORD = lambda c: sorted([s for s in c if c[s][0] > 0], key=lambda s: c[s][2])
def J(cf, S=150):   # лог-рост по полугодиям: среднее трёх сценариев
    return np.mean([np.log(R.run(cf, S=S, **k)[:, :, 0] / 100) for k in ({"slip": .5}, {"slip": 1.}, {"slip": .5, "cap": 60})], axis=0)
def show(n, c, base=None):
    f = R.run([c], full=1, S=400); g = R.run([c], full=1, S=400, slip=1.); h = R.run([c], S=300)[0, :, 0]; print(f"{n:46} 2025 ${f[0,0,0]:7,.0f} (5% {f[0,0,1]:6,.0f} худш {f[0,0,2]:5,.0f} прос {f[0,0,3]:.0%}) 2026 ${f[0,1,0]:7,.0f} (5% {f[0,1,1]:6,.0f} худш {f[0,1,2]:5,.0f} прос {f[0,1,3]:.0%}) | −1%: {g[0,0,0]:6,.0f} {g[0,1,0]:6,.0f} | полугодия " + " ".join(f"{v:5.0f}" for v in h), flush=True)
def v(c, s, sz=None, mx=None, pr=None): c = copy.deepcopy(c); a = c.get(s, (0, 99, 9)); c[s] = (a[0] if sz is None else sz, a[1] if mx is None else mx, a[2] if pr is None else pr); return c
def excl(c, s):
    for g in (("кс", "кс50"), ("набор20", "набор50")):
        if s in g and c[s][0] > 0:
            for o in g:
                if o != s and o in c: c[o] = (0, *c[o][1:])
    return c
def nbrs(c, lock=()):
    o = []
    for s in N:
        if s in lock: continue
        a = c.get(s, (0, 99, 9))
        for sz in (0, .25, .5, 1.):
            for mx in (1, 2, 99):
                if sz == 0 and mx != 99: continue
                if (sz, mx) != (a[0], a[1]) and not (sz == 0 and a[0] == 0): o.append((f"{s}: {sz}×{mx}", excl(v(c, s, sz, mx, a[2] if a[0] else 9), s)))
        if a[0] > 0:
            L = [x for x in ORD(c) if x != s]; P = [c[x][2] for x in L]; pts = [P[0] - 1] + [(p + q) / 2 for p, q in zip(P, P[1:])] + [P[-1] + 1]
            for k, p in enumerate(pts): 
                if p != a[2]: o.append((f"{s} на место {k+1}", v(c, s, pr=p)))
    return o
def opt(c, hv, lock=(), eps=.012, mx=14, quiet=False):
    j = J([c])[0, hv].mean()
    for _ in range(mx):
        B = nbrs(c, lock); q = J([x[1] for x in B])[:, hv].mean(1); i = int(q.argmax())
        if q[i] < j + eps: break
        c, j = B[i][1], q[i]
        if not quiet: print(f"   {B[i][0]:26} лог-рост {j:.3f}", flush=True)
    return c
if __name__ == "__main__":
    M = sys.argv[1]
    if M == "one":
        print("доля — во сколько раз меняется итог полугодия (25-1, 25-2, 26-1, 26-2), 3 сценария вместе"); show("сейчас", NOW); j0 = J([NOW], 300)[0]; L = []
        for s in NOW: L += [(f"без «{s}»", v(NOW, s, 0))] + [(f"{s} размер {z}", v(NOW, s, z)) for z in (.25, .5, 1.) if z != NOW[s][0]] + [(f"{s} первым", v(NOW, s, pr=-1)), (f"{s} последним", v(NOW, s, pr=8))]
        for s in N:
            if s not in NOW: L += [(f"+ {s} {z}×{m}", excl(v(NOW, s, z, m, 5.9 if s != "кс50" else 5.6), s)) for z in (.25, .5, 1.) for m in (1, 2)]
        q = J([x[1] for x in L], 300); 
        for i in np.argsort(-(q - j0).mean(1)): d = np.exp(q[i] - j0); print(f"{L[i][0]:28} среднее ×{np.exp((q[i]-j0).mean()):.3f}  " + " ".join(f"×{z:.2f}" for z in d) + ("  ВО ВСЕХ ЛУЧШЕ" if (d > 1).all() else "  во всех хуже" if (d < 1).all() else ""))
    if M == "opt":
        cand = [s for s in N if s not in NOW]
        for nm, lock in (("только боевые стратегии (и выход сквиза 50)", [s for s in cand if s != "кс50"]), ("всё, включая бумагу", [])):
            print("\n###", nm); c = opt(NOW, [0, 1, 2, 3], lock); show("сейчас", NOW); show("ИТОГ", c); print("   порядок:", [(s, c[s][0], c[s][1]) for s in ORD(c)]); G = []
            for h in range(4):
                k = opt(NOW, [x for x in range(4) if x != h], lock, quiet=True); d = J([k, NOW], 300)[:, h]; G.append(np.exp(d[0] - d[1])); print(f"   честная проверка: подобрано без полугодия {h+1} → в нём ×{G[-1]:.2f}; изменения:", [(s, k[s][0], k[s][1]) for s in ORD(k)], flush=True)
            print("   среднее на невиданных:", np.exp(np.mean(np.log(G))).round(3))
