"""mm_trace: без обвала 10.10.2025 и проверка единственной зацепки — фандинг 7д выше обычного + OI/капа, лонг на 7/14 дней с фандингом и сделками."""
import numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore")
src = open("mm_trace.py").read(); src = src.replace("P, V, T = pd.DataFrame(P), pd.concat(V), pd.DataFrame(T);", 'P, V, T = pd.DataFrame(P), pd.concat(V), pd.DataFrame(T); P = P[~pd.to_datetime(P.t, unit="ms").dt.strftime("%Y-%m-%d").isin(["2025-10-08", "2025-10-09", "2025-10-10", "2025-10-11"])];')
exec(src[:src.index('print("\\nДНИ ВОКРУГ')])
R = []
for s, g in d.groupby("s", sort=False):
    if len(g) < 40: continue
    o, h, l, c, f = (g[x].to_numpy(float) for x in ("o", "h", "l", "c", "f")); f = np.nan_to_num(f); N = len(g); t = g.t.to_numpy()
    for i in range(30, N - 15):
        f7 = f[i - 6:i + 1].sum()
        if f7 < .25: continue
        e = o[i + 1]; r = {"s": s, "t": t[i], "f7": f7, "oc": g.oiv.iat[i] / (g.cap.iat[i] * 1e6) * 100, "ц7": (c[i] / c[i - 7] - 1) * 100}
        for n in (7, 14):
            pk, y, fu, a = e, None, 0, False
            for j in range(i + 1, i + 1 + n):
                st = max(e * .85, pk * .85 if pk >= e * 1.2 else 0)
                if l[j] <= st: y = min(st, o[j]); break
                fu += f[j]; pk = max(pk, h[j])
            y = c[i + n] if y is None else y; r[f"сд{n}"] = (y / e - 1) * 100 - fu - .3
        R.append(r)
R = pd.DataFrame(R); dt_ = pd.to_datetime(R.t, unit="ms"); R["y"] = dt_.dt.year; R["w"] = R.t // (7 * 864 * 10**5)
def m(x, c): 
    if len(x) < 10: return f"— ({len(x)})"
    u = (x[c] - x[c].mean()).groupby(x.w).sum(); return f"{x[c].mean():+.2f}±{(u**2).sum()**.5/len(x):.2f} ({len(x)})"
print("\nФандинг 7д и OI/капа → лонг, стоп 15, после +20% откат 15")
for a, b in ((.25, .4), (.4, .7), (.7, 1.5), (1.5, 99)):
    for k in (0, 10, 20): x = R[R.f7.between(a, b) & (R.oc >= k if k else True)]; print(f"фандинг {a}–{b}%, OI/капа≥{k}", *(f"{n}д {y}: {m(x[x.y == y], f'сд{n}')}" for n in (7, 14) for y in (2025, 2026)))
