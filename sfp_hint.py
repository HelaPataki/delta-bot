import io, contextlib, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()): exec(open("ta_short_an.py").read().split('if __name__')[0])
A = pd.read_csv("results/ta_short/daily.csv.gz"); D = 86400000; T = pd.concat([pd.read_csv(f"results/combo_final{y}_trades.csv").assign(y=y) for y in (2025, 2026)]).reset_index(drop=True); T["кто"] = np.where(T["стратегия"].isin(["L3", "L3f", "лонг"]), "ЛОНГИ", "ШОРТЫ")
cov = set(A.s)
for sg in ("ложный пробой максимума", "двойная вершина", "пробой уровня 10 дней"):
    B = {s: g.t.sort_values().to_numpy() for s, g in A[A["сетап"] == sg].groupby("s")}
    for dd in (3, 7):
        f = np.array([s in B and (lambda j: j > 0 and v - B[s][j - 1] <= dd * D)(np.searchsorted(B[s], v, side="right")) for s, v in zip(T["монета"], T["вход"])]); print(f"\n{sg}, был за {dd} дн до входа (средняя сделки, n)")
        for k in ("ЛОНГИ", "ШОРТЫ", "разблокировка", "upbit", "новости", "L3"):
            m = ((T["кто"] == k) | (T["стратегия"] == k)) & T["монета"].isin(cov); o = []
            for y in (2025, 2026): a, b = T.r[m & f & (T.y == y)], T.r[m & ~f & (T.y == y)]; o.append(f"{y}: был {a.mean():+5.1f} (n{len(a)}) / не был {b.mean():+5.1f} (n{len(b)})")
            print(f"  {k:14s} " + "   ".join(o))
