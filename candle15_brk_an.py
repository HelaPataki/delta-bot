"""Ордер на тик выше верха 15м-свечи ×100+, живёт сутки. Подбор 2022–24, проверка 2025–26."""
import glob, itertools, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
A = pd.concat([pd.read_csv(f) for f in sorted(glob.glob("results/candle15_brk/y*.csv.gz"))]).reset_index(drop=True).copy(); d = pd.to_datetime(A.t, unit="ms"); A["y"] = d.dt.year; A["d"] = d.dt.date; P = (A.y <= 2024, A.y > 2024)
def cl(X, c):
    X = X.dropna(subset=[c]); n = len(X)
    if n < 8: return f"— ({n})"
    mu = X[c].mean(); u = (X[c] - mu).groupby(X.d).sum(); return f"{mu:+.2f}±{(u**2).sum()**.5/n:.2f} ({n}, {(X[c]>0).mean():.0%})"
def row(nm, w, c): X = A[w].dropna(subset=[c]); print(f"{nm:42} {c:14}", cl(X[X.y <= 2024], c), "|", cl(X[X.y > 2024], c), "|", " ".join(f"{y}:{X[X.y==y][c].mean():+.1f}" for y in range(2022, 2027)))
G, R = A["тело"] > 0, A["тело"] < 0; al = A.x > 0
print(A.groupby("y").size().to_dict(), "зелёных", G.mean().round(2), "сработал лонг", A["л мин"].notna().mean().round(2), "медиана мин", A["л мин"].median(), "шорт", A["ш мин"].notna().mean().round(2))
print("спор", {s: A[A["л мин"].notna()][f"л спор {s}"].mean().round(3) for s in ("5", "10", "15", "край", "сер")})
print("\nВСЕ свечи, лонг: все выходы")
for st in ("5", "10", "15", "край", "сер"):
    for tk in ("10", "20", "30", "1R", "2R", "0"): row("все", al, f"л с{st} т{tk} 3д")
for c in ("л с10 т20 1д", "л с10 т20 7д", "л с15 т0 1д", "л с15 т0 7д"): row("все", al, c)
C = {"зелёная": G, "красная": R, "тело≥4": A["тело"] >= 4, "тело≥10": A["тело"] >= 10, "|тело|<2": A["тело"].abs() < 2, "×200+": A.x >= 200, "×500+": A.x >= 500, "объём≥$1M": A.q >= 1e6, "объём≥$5M": A.q >= 5e6, "сут≥$3M": A["сут $"] >= 3e6, "фитиль верх≥3%": A["до верха"] >= 3, "закр у верха": A["до верха"] < 1, "тихо 24ч": A["ход24"].abs() < 5, "верх=макс 30д": A["к макс30"] >= 0, "покупки≥55%": A["покупки"] >= .55, "сраб ≤1ч": A["л мин"] <= 60, "сраб 1–4ч": A["л мин"].between(61, 240), "сраб >4ч": A["л мин"] > 240, "OI свечи≥5": A["OI"] >= 5, "OI свечи<0": A["OI"] < 0, "толпа вх<1": A["л толпа"] < 1, "толпа вх<0.7": A["л толпа"] < .7, "толпа вх<0.5": A["л толпа"] < .5, "толпа вх>2": A["л толпа"] > 2, "толпаΔ≤−20": A["толпаΔ"] <= -20, "OI вх≥10": A["л OI"] >= 10}
print("\nПО УСЛОВИЯМ (лонг)")
for n, w in C.items(): row(n, w, "л с10 т20 3д"); row(n, w, "л скрай т2R 3д")
print("\nЗЕРКАЛО: шорт под низ")
for n in ("зелёная", "красная", "×200+", "верх=макс 30д", "толпаΔ≤−20"): row(n, C[n], "ш с10 т20 3д"); row(n, C[n], "ш с15 т0 3д")
row("все", al, "ш с10 т20 3д"); T = []
for sn in "лш":
    cols = [c for c in A if c.startswith(f"{sn} с") and "спор" not in c]
    for r in (0, 1, 2):
        for cc in itertools.combinations(C, r):
            w = al.copy()
            for c in cc: w &= C[c] & (A[f"{sn} мин"].notna())
            X, Y = A.loc[w & P[0], cols], A.loc[w & P[1], cols]
            if X[cols[0]].count() < 80 or Y[cols[0]].count() < 80: continue
            T.append(pd.DataFrame({"сд": sn, "усл": " & ".join(cc) or "все", "выход": cols, "a": X.mean().values, "ta": (X.mean() / X.std() * X.count() ** .5).values, "na": X.count().values, "b": Y.mean().values, "tb": (Y.mean() / Y.std() * Y.count() ** .5).values, "nb": Y.count().values}))
T = pd.concat(T); print("\nвариантов", len(T), "из плюсовых 22–24 плюс в 25–26:", (T[T.a > 0].b > 0).mean().round(2), "корр", T.a.corr(T.b).round(2))
for sn in "лш": q = T[T["сд"] == sn]; print("доля плюс 22-24", sn, (q.a > 0).mean().round(2), "25-26", (q.b > 0).mean().round(2)); print(q.sort_values("ta", ascending=False).drop_duplicates("усл").head(12).round(2).to_string(index=False)); u = q.assign(mn=q[["ta", "tb"]].min(axis=1)).sort_values("mn", ascending=False); print("значимо в обоих", (u.mn > 2).sum(), "из", len(q)); print(u.drop_duplicates("усл").head(15).round(2).to_string(index=False))
