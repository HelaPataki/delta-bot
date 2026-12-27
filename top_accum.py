"""Зацепка MAGMA (27.12.2026): топы 14 дней наращивают лонг (L/S по позициям), а OI падает → памп? Дневные данные всех фьючерсов. ПРАВИЛА ДО ЗАПУСКА.
Условие: tp/tp(14 дн назад) ≥ a (1.1/1.2/1.35), OI (в монетах или $/цена)/OI(14) ≤ b (1.0/0.95/0.9). Вход — открытие следующего дня. Памп: максимум ≥ +25% за 3 / 7 дней. Контроль — все дни; те же дни (рынок); зеркало (топы сокращают)."""
import numpy as np, pandas as pd
d = pd.read_csv("results/slide26/all.csv.gz").sort_values(["s", "t"]); print("период", pd.to_datetime([d.t.min(), d.t.max()], unit="ms"), "монет", d.s.nunique(), list(d.columns)); D = 86400000; P = []
for s, g in d.groupby("s", sort=False):
    if len(g) < 40: continue
    g = g.reset_index(drop=True); o, h, l, c, q = (g[x].to_numpy(float) for x in "ohlcq"); n = len(g); oi = pd.Series(g.oi.to_numpy(float)) / c; tp, ta, ls = (pd.Series(g[x].to_numpy(float)) for x in ("tp", "ta", "ls")); f = pd.DataFrame({"s": s, "t": g.t, "dtp": tp / tp.shift(14), "dta": ta / ta.shift(14), "dls": ls / ls.shift(14), "doi": oi / oi.shift(14), "tp": tp, "ls": ls, "ход14": c / pd.Series(c).shift(14) - 1, "q": pd.Series(q).rolling(14).median(), "об": q / pd.Series(q).rolling(30, min_periods=15).median(), "разм": ((g.h - g.l) / g.c).rolling(14).mean()})
    fd = np.r_[0, np.cumsum(g.f.fillna(0).to_numpy(float))]
    # плавность: сколько из 14 дней tp рос
    f["плавно"] = (tp.diff() > 0).rolling(14).mean()
    for k in (3, 7, 14): f[f"макс{k}"] = [h[i + 1:i + 1 + k].max() / o[i + 1] - 1 if i + 1 + k <= n else np.nan for i in range(n)]; f[f"ход+{k}"] = [(o[i + 1 + k] / o[i + 1] - 1) * 100 - (fd[i + 1 + k] - fd[i + 1]) if i + 1 + k < n else np.nan for i in range(n)]
    R = []
    for i in range(n):
        if i + 15 > n: R.append(np.nan); continue
        e = o[i + 1]; pk = 1; r = None
        for j in range(i + 1, min(i + 15, n)):
            S = max(.85, pk * .9 if pk >= 1.2 else 0)
            if l[j] / e <= S: r = min(S, o[j] / e); break
            pk = max(pk, h[j] / e)
        R.append(((r if r else c[min(i + 14, n - 1)] / e) - 1) * 100 - .3)
    f["подв"] = R; P.append(f)
A = pd.concat(P, ignore_index=True); A = A[(A.q >= 3e5)].replace([np.inf, -np.inf], np.nan).dropna(subset=["dtp", "doi"]); A["y"] = pd.to_datetime(A.t, unit="ms").dt.to_period("Q").astype(str)
for k in (3, 7, 14): A[f"ход+{k}м"] = A[f"ход+{k}"] - A.groupby("t")[f"ход+{k}"].transform("median")
def show(nm, z):
    # неперекрывающиеся: не чаще раза в 7 дней на монету
    z = z.sort_values(["s", "t"]); keep, last = [], {}
    for i, s, t in zip(z.index, z.s, z.t):
        if t - last.get(s, -1e18) >= 7 * D: keep.append(i); last[s] = t
    w = z.loc[keep]; e = lambda x: f"{w[x].mean():+5.2f}±{w[x].std()/max(len(w),1)**.5:.2f}"
    print(f"{nm:44s} дней {len(z):6d} случаев {len(w):5d} | памп ≥25% за 3д {(w['макс3']>=.25).mean():5.1%}, 7д {(w['макс7']>=.25).mean():5.1%}, ≥50% 14д {(w['макс14']>=.5).mean():5.1%} | ход +3д {e('ход+3')} +7д {e('ход+7')} против рынка {e('ход+7м')} | стоп15+подв {e('подв')}")
show("все дни", A)
for a in (1.1, 1.2, 1.35):
    for b in (1., .95, .9): show(f"топы ×≥{a}, OI ≤{b}", A[(A.dtp >= a) & (A.doi <= b)])
show("зеркало: топы ≤0.83, OI ≤0.95", A[(A.dtp <= .83) & (A.doi <= .95)]); show("топы ×≥1.2, OI любой", A[A.dtp >= 1.2]); show("топы ×≥1.2, OI растёт ≥1.1", A[(A.dtp >= 1.2) & (A.doi >= 1.1)]); show("только OI ≤0.9", A[A.doi <= .9])
M = (A.dtp >= 1.2) & (A.doi <= .95); show("как MAGMA: + толпа в лонге ≥1.2, ход14 ±15%", A[M & (A.ls >= 1.2) & (A["ход14"].abs() <= .15)]); show("  контроль: толпа ≥1.2, ход14 ±15%, OI ≤0.95", A[~M & (A.doi <= .95) & (A.ls >= 1.2) & (A["ход14"].abs() <= .15)]); show("  + плавный рост топов (≥60% дней)", A[M & (A["плавно"] >= .6)])
print("\nпо кварталам: топы ×≥1.2, OI ≤0.95"); [show("  " + y, z) for y, z in A[M].groupby("y")]; print("все дни:"); [show("  " + y, z) for y, z in A.groupby("y")]
