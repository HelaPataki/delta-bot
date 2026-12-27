"""Анализ candle15: подбор 2022–24, проверка 2025–26. Условия выписаны заранее (удержание, толпа, OI и их пары)."""
import glob, itertools, numpy as np, pandas as pd
A = pd.concat([pd.read_csv(f) for f in sorted(glob.glob("results/candle15/y*.csv.gz"))]); A["y"] = pd.to_datetime(A.t, unit="ms").dt.year; A["нед"] = A.t // (7 * 864 * 10**5)
P = {"22–24": A.y <= 2024, "25–26": A.y >= 2025}; S = A.kind == "с"; G = A["тело"] > 0
def m(x, w=None):
    x = x.dropna()
    if len(x) < 5: return f"— ({len(x)})"
    z = x.groupby(A.loc[x.index, "нед"]).sum() if False else None
    return f"{x.mean():+.2f}±{x.std()/len(x)**.5:.2f} ({len(x)})"
A = A.reset_index(drop=True); P = {"22–24": A.y <= 2024, "25–26": A.y >= 2025}; S = A.kind == "с"; G = A["тело"] > 0
print(A.groupby(["kind", "y"]).size().unstack().to_string())
print("\n1. Без условий, стоп 15 без тейка: сразу / через 4ч / 24ч; контроль")
for nm, w in {"зелёная": S & G, "красная": S & ~G, "зел ×100+": S & G & (A.x >= 100), "зел ×200+ тело≥10": S & G & (A.x >= 200) & (A["тело"] >= 10), "кр ×100+": S & ~G & (A.x >= 100), "контроль": ~S}.items():
    for sd in "лш":
        for hd in ("1д", "3д", "7д"):
            print(f"{nm:18}{sd} {hd}", " | ".join(f"{dl}: " + " / ".join(m(A.loc[w & P[p], f"{dl} {sd} с15 т0 {hd}"]) for p in P) for dl in (("0",) if nm == "контроль" else ("0", "1ч", "4ч", "24ч"))))
print("\n2. Признаки по пятым долям: лонг и шорт с15 т0 3д")
for gg, w0 in (("ЗЕЛ", S & G), ("КР", S & ~G)):
    for dl in ("0", "1ч", "4ч", "24ч"):
        for f in [f"{dl} {z}" for z in ("доля", "верх", "OI", "толпа", "толпаΔ", "топ", "топΔ", "OI$/сут", "объём", "мин доля")] + ["x", "тело", "покупки", "хвост", "ход24", "ход7д", "к макс30", "сут $", "фандинг"]:
            if f not in A or A.loc[w0, f].notna().sum() < 300: continue
            qs = A.loc[w0 & P["22–24"], f].quantile([.2, .4, .6, .8]).to_numpy(); b = np.searchsorted(qs, A[f]); b = np.where(A[f].isna(), -1, b); o = []
            for z in range(5):
                v = [A.loc[w0 & P[p] & (b == z), f"{dl} л с15 т0 3д"].mean() for p in P]; v2 = [A.loc[w0 & P[p] & (b == z), f"{dl} ш с15 т0 3д"].mean() for p in P]; o.append(f"{v[0]:+.1f}/{v[1]:+.1f} ш{v2[0]:+.1f}/{v2[1]:+.1f}")
            print(gg, dl, f"{f:12}", np.round(qs, 2), " | ".join(o))
print("\n3. Условия и пары, все выходы")
T = []
for gg, w0 in (("зел", S & G), ("кр", S & ~G)):
    for dl in ("0", "1ч", "4ч", "24ч"):
        C = {"—": S, "×100+": A.x >= 100, "тело≥10": A["тело"].abs() >= 10, "тихо (24ч<5%)": A["ход24"].abs() < 5, "сут<$10M": A["сут $"] < 1e7, "OI>0 +10%": A[f"{dl} OI"] >= 10, "OI +3..10": A[f"{dl} OI"].between(3, 10), "OI<0": A[f"{dl} OI"] < 0, "OI≤−10": A[f"{dl} OI"] <= -10, "толпа<1": A[f"{dl} толпа"] < 1, "толпа<0.7": A[f"{dl} толпа"] < .7, "толпа<0.5": A[f"{dl} толпа"] < .5, "толпа>2": A[f"{dl} толпа"] > 2, "толпа ушла −20%": A[f"{dl} толпаΔ"] <= -20, "толпа пришла +10%": A[f"{dl} толпаΔ"] >= 10, "топ >1.5": A[f"{dl} топ"] > 1.5, "топ<1": A[f"{dl} топ"] < 1}
        if dl != "0": C.update({"держит ≥.8": A[f"{dl} доля"] >= .8, "выше верха": A[f"{dl} верх"] > 0, "отдала >½": A[f"{dl} доля"] < .5, "отдала всё": A[f"{dl} доля"] < 0, "не падала ниже ½": A[f"{dl} мин доля"] >= .5})
        for r in (1, 2, 3):
            for cc in itertools.combinations([c for c in C if c != "—"], r) if r else []:
                w = w0
                for c in cc: w = w & C[c]
                a, b = w & P["22–24"], w & P["25–26"]
                if a.sum() < 80 or b.sum() < 80: continue
                cols = [c for c in A if c.startswith(f"{dl} л с") or c.startswith(f"{dl} ш с")]; X = A.loc[a, cols]; Y = A.loc[b, cols]
                T.append(pd.DataFrame({"цв": gg, "вход": dl, "усл": " & ".join(cc), "выход": [c[len(dl) + 1:] for c in cols], "a": X.mean().values, "ta": (X.mean() / X.std() * len(X) ** .5).values, "na": len(X), "b": Y.mean().values, "tb": (Y.mean() / Y.std() * len(Y) ** .5).values, "nb": len(Y), "r": r}))
T = pd.concat(T).reset_index(drop=True); T["сд"] = T["выход"].str[0]; T.to_csv("/tmp/T.csv", index=False)
print("вариантов", len(T), "| доля плюс в 25–26 среди плюс 22–24:", round((T[T.a > 0].b > 0).mean(), 2), "| корреляция", round(T.a.corr(T.b), 2))
for sd in "лш":
    Q = T[T["сд"] == sd]; print("\n", sd, "лучшие по 22–24 (по одному на условие)"); print(Q.sort_values("ta", ascending=False).drop_duplicates(["цв", "вход", "усл"]).head(25).round(2).to_string(index=False))
    U = Q[(Q.ta > 2) & (Q.tb > 2)]; print(sd, "значимо в обоих:", len(U), "из", len(Q)); print(U.assign(mn=U[["ta", "tb"]].min(axis=1)).sort_values("mn", ascending=False).drop_duplicates(["цв", "вход", "усл"]).head(25).round(2).to_string(index=False))
