"""Сводка Вайкоффа: сделка / сверх случайного входа той же недели и стороны ± ошибка (по неделям)."""
import numpy as np, pandas as pd
A = pd.read_csv("results/wyckoff/daily.csv.gz"); X5 = list("AECDF"); d = pd.to_datetime(A.t, unit="ms"); A["y"] = d.dt.year; A["w"] = A.t // (7 * 86400000)
st = pd.read_csv("results/alts_down/daily.csv.gz", usecols=["s", "t", "q"]); st["we"] = pd.to_datetime(st.t, unit="ms").dt.dayofweek >= 5; r = st.groupby(["s", "we"]).q.median().unstack(); A = A[~A.s.isin(r.index[(r[True] / r[False]) <= .25])]
for sd in (-1, 1):
    m = A["напр"] == sd; B = A[m & (A["сетап"] == "случайно")].groupby("w")[X5].mean().rolling(3, center=True, min_periods=1).mean()
    for x in X5: A.loc[m, x + "+"] = A.loc[m, x] - A.loc[m, "w"].map(B[x])
A = A[A.y >= 2021].sort_values(["t", "W"]); A["ранг"] = A.groupby(A.t // (30 * 86400000))["оборот"].rank(pct=True)
def uniq(z): return z.drop_duplicates(["s", "t", "сетап", "напр"])
def cell(z, x): g = z.groupby("w")[[x, x + "+"]].mean(); return f"{g[x].mean():+.1f}/{g[x+'+'].mean():+.1f}±{g[x+'+'].std()/max(1,len(g))**.5:.1f}"
def table(Z, nm):
    o = []
    for (sd, s), z in Z.groupby(["напр", "сетап"]):
        a, b = z[z.y <= 2024], z[z.y >= 2025]; row = {"": "ШОРТ" if sd < 0 else "ЛОНГ", "сетап": s, "n": f"{len(a)}/{len(b)}"}
        for x in X5: row[x + " 21-24"] = cell(a, x) if len(a) > 20 else "—"; row[x + " 25-26"] = cell(b, x) if len(b) > 20 else "—"
        o.append(row)
    print("\n" + nm); print(pd.DataFrame(o).to_string(index=False))
def yr(nm, z, x): g = z.groupby(["y", "w"])[[x, x + "+"]].mean().groupby("y").mean(); print(f"{nm:70s} {x} n={len(z):5d} " + " ".join(f"{y%100}:{a:+.1f}/{b:+.1f}" for y, a, b in zip(g.index, g[x], g[x + "+"])))
R_ = A["сетап"] == "случайно"; ctx = A["ход до"] >= .30
if __name__ == "__main__":
    print("строк", len(A), "монет", A.s.nunique())
    table(uniq(A), "ЛЮБОЙ БОКОВИК"); table(uniq(A[ctx | R_]), "КЛАССИКА: шорт — боковик после роста ≥35%, лонг — после падения ≥26%")
    table(uniq(A[~ctx | R_]), "БОКОВИК БЕЗ ТАКОГО ХОДА ДО (продолжение)")
    for W in (84, 168, 270): table(A[(ctx & (A.W == W)) | R_], f"КЛАССИКА, окно {W//6} дн")
    table(uniq(A[(ctx & (A["прод/пок"] * 1. >= 1.05)) | R_]), "КЛАССИКА + в боковике объём на красных свечах больше на 5%")
    table(uniq(A[(ctx & (A["прод/пок"] <= .95)) | R_]), "КЛАССИКА + объём на зелёных больше на 5%")
