"""Плавный памп без огромного объёма (пример BTW 17.11–04.12.2026, +1072%): вход на ходу. ЗАФИКСИРОВАНО ДО ЗАПУСКА 27.12.2026.
Закрытие дня: рост за k дней (5/7/10/14) ≥ g (25/40/60%); ни одного дня с оборотом ≥×10 медианы 20 дней за 14 дней; самый большой день ≤ половины роста (плавно) или любой; закрытие в 5% от максимума k дней; оборот дня ≥ $1M.
Толпа (с 2025): любая / L/S<1 / <0,7. Следы: покупки 30д и OI/капа в верхних 20% (пороги 2025).
Вход — следующее открытие, стоп 15, после +a% откат c% (20/10, 20/20, 50/10, 50/20), 14 и 30 дней; максимум — только прошлых дней; −0,3%, фандинг. Одна позиция на монету. Подбор 2025, проверка 2026; без толпы — ещё 2021–24. Контроль — то же, но С днём ×10."""
import itertools, warnings, numpy as np, pandas as pd; warnings.filterwarnings("ignore")
NC = set(open("results/candle15_brk/noncoin.txt").read().split()) | {"BTCUSDT", "ETHUSDT"}; EX = [(a, c, n) for a, c in ((20, 10), (20, 20), (50, 10), (50, 20)) for n in (14, 30)]
def tr(o, h, l, c, f, i, a, cb, n):
    e = o[i + 1]; pk, fu = e, 0; z = min(i + 1 + n, len(o))
    for j in range(i + 1, z):
        sp = max(e * .85, pk * (1 - cb / 100) if pk >= e * (1 + a / 100) else 0)
        if l[j] <= sp: return (min(sp, o[j]) / e - 1) * 100 - fu - .3, j
        fu += f[j]; pk = max(pk, h[j])
    return (c[z - 1] / e - 1) * 100 - fu - .3, z - 1
def build(path):
    d = pd.read_csv(path); d = d[~d.s.isin(NC)].sort_values(["s", "t"]); R = []
    for s, g in d.groupby("s", sort=False):
        if len(g) < 50: continue
        o, h, l, c, q, tb = (g[x].to_numpy(float) for x in ("o", "h", "l", "c", "q", "tb")); f = np.nan_to_num(g.f.to_numpy(float)); t = g.t.to_numpy(); N = len(g); med = pd.Series(q).rolling(20).median().shift(1).to_numpy(); x = q / med; big = pd.Series(x).rolling(14, min_periods=1).max().to_numpy(); r = c / np.r_[c[0], c[:-1]] - 1
        ls = g.ls.to_numpy(float) if "ls" in g else np.full(N, np.nan); b30 = (pd.Series((2 * tb - 1) * q).rolling(30, min_periods=15).sum() / pd.Series(q).rolling(30, min_periods=15).sum()).to_numpy() * 100; oc = g.oiv.to_numpy(float) / g.cap.to_numpy(float) / 1e4 if "oiv" in g else np.full(N, np.nan)
        for i in range(30, N - 2):
            if q[i] < 1e6: continue
            w = {}
            for k in (5, 7, 10, 14):
                m = c[i] / c[i - k] - 1
                if m >= .25 and c[i] >= .95 * h[i - k + 1:i + 1].max(): w[f"г{k}"] = m; w[f"пл{k}"] = r[i - k + 1:i + 1].max() / m
            if w: R.append({"s": s, "t": t[i], "y": pd.Timestamp(t[i], unit="ms").year, "big": big[i], "ls": ls[i], "b30": b30[i], "oc": oc[i], **w, **{f"{e}": v for e in EX for v in [tr(o, h, l, c, f, i, *e)]}})
    return pd.DataFrame(R)
def pick(X, w, e):
    last, k = {}, []
    for a in X[w].sort_values(["s", "t"]).itertuples(): 
        ok = a.t >= last.get(a.s, 0); 
        if ok: v, j = X.at[a.Index, str(e)]; k.append((a.Index, v)); last[a.s] = a.t + 864e5 * 3
    return pd.Series(dict(k)) if k else pd.Series(dtype=float)
def f(X, v): 
    if len(v) < 20: return f"— ({len(v)})"
    u = (v - v.mean()).groupby(X.t[v.index] // (7 * 864 * 10**5)).sum(); return f"{v.mean():+5.1f}±{(u**2).sum()**.5/len(v):.1f} ({len(v)}, {(v>0).mean():.0%}, без3 {v.drop(v.nlargest(3).index).mean():+.1f})"
A, O_ = build("results/slide26/all.csv.gz"), build("results/alts_down/daily.csv.gz"); O_ = O_[O_.y.between(2021, 2024)]; A = A[A.y >= 2025]; q = A[A.y == 2025]; hb, ho = -1.1, 7.1; T = []
for k, g, pl, sm in itertools.product((5, 7, 10, 14), (.25, .4, .6), (.5, 9), ("без ×10", "с ×10")):
    base = lambda X: (X.get(f"г{k}") >= g) & (X.get(f"пл{k}") <= pl) & ((X.big < 10) if sm == "без ×10" else (X.big >= 10))
    for cn, cf in {"любая": lambda X: X.s != "", "L/S<1": lambda X: X.ls < 1, "L/S<0.7": lambda X: X.ls < .7, "следы": lambda X: (X.b30 >= hb) & (X.oc >= ho), "следы+L/S<1": lambda X: (X.b30 >= hb) & (X.oc >= ho) & (X.ls < 1)}.items():
        for e in EX:
            a = pick(A[A.y == 2025], base(A[A.y == 2025]) & cf(A[A.y == 2025]), e); b = pick(A[A.y == 2026], base(A[A.y == 2026]) & cf(A[A.y == 2026]), e)
            if min(len(a), len(b)) < 25: continue
            o = pick(O_, base(O_), e) if cn == "любая" else None
            T.append([f"{k}д ≥{g:.0%} {'плавно' if pl < 1 else 'любой'} {sm} {cn} вых{e}", a.mean(), a.mean() / a.std() * len(a) ** .5, b.mean(), b.mean() / b.std() * len(b) ** .5, f(A, a), f(A, b), f(O_, o) if o is not None else "", sm])
T = pd.DataFrame(T, columns=["n", "a", "ta", "b", "tb", "2025", "2026", "2021–24", "sm"]); print(len(T), "вариантов; плюс в 2025:", (T.a > 0).mean().round(2), "в 2026:", (T.b > 0).mean().round(2), "корр", T.a.corr(T.b).round(2), "\nсреднее без ×10 / с ×10:", T.groupby("sm")[["a", "b"]].mean().round(2).to_dict())
S = lambda q: print(q[["n", "2025", "2026", "2021–24"]].to_string(index=False))
for sm in ("без ×10", "с ×10"): u = T[T.sm == sm]; print(f"\n{sm}: лучшие по 2025"); S(u.sort_values("ta", ascending=False).head(12)); print(f"{sm}: лучшие по худшему из двух лет"); S(u.assign(m=u[["ta", "tb"]].min(axis=1)).sort_values("m", ascending=False).head(12))
