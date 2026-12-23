"""Сводка: сетап × выход, прибыль и «сверх случайного входа той же недели», подбор 2021–2024, проверка 2025–2026."""
import numpy as np, pandas as pd
A = pd.read_csv("results/smc_short/daily.csv.gz"); d = pd.to_datetime(A.t, unit="ms"); A["y"] = d.dt.year; A["w"] = A.t // (7 * 86400000)
st = pd.read_csv("results/alts_down/daily.csv.gz", usecols=["s", "t", "q"]); st["we"] = pd.to_datetime(st.t, unit="ms").dt.dayofweek >= 5; r = st.groupby(["s", "we"]).q.median().unstack(); A = A[~A.s.isin(r.index[(r[True] / r[False]) <= .25])]
qq = st.assign(m=st.t // (30 * 86400000)).groupby(["m", "s"]).q.median(); big = qq.groupby(level=0).rank(ascending=False) <= 30; A = A[~pd.MultiIndex.from_arrays([A.t // (30 * 86400000) - 1, A.s]).map(big).fillna(False).astype(bool)]
B = A[A["сетап"] == "случайно"].groupby("w")[list("AECD")].mean().rolling(3, center=True, min_periods=1).mean(); 
for x in "AECD": A[x + "+"] = A[x] - A.w.map(B[x])
A = A[A.y >= 2021]; A["пер"] = np.where(A.y <= 2024, "21-24", "25-26")
def cell(z, x): g = z.groupby("w")[[x, x + "+"]].mean(); return f"{g[x].mean():+.1f}/{g[x + '+'].mean():+.1f}±{g[x + '+'].std() / max(1, len(g)) ** .5:.1f}"
def table(A, nm, ex="AECD"):
    o = []
    for s, z in A.groupby("сетап"):
        row = {"сетап": s, "n": f"{(z.y <= 2024).sum()}/{(z.y >= 2025).sum()}"}
        for x in ex: row[x + " 21-24"], row[x + " 25-26"] = (cell(z[z["пер"] == p], x) if (z["пер"] == p).sum() > 20 else "—" for p in ("21-24", "25-26"))
        o.append(row)
    print("\n" + nm); print(pd.DataFrame(o).to_string(index=False))
if __name__ == "__main__":
    print("сделок", len(A), "монет", A.s.nunique(), "дней в сделке", A[["Aдн", "Eдн", "Cдн", "Dдн"]].mean().round(1).to_dict())
    table(A, "ВСЕ (сделка / сверх случайного ± ошибка)"); table(A[A["объём x"] >= 2], "С ОБЪЁМОМ ×2", "AECD"); table(A[A["ниже MA50д"] == True], "ТРЕНД ВНИЗ (ниже средней 50 дней)", "AECD"); table(A[(A["ход30"] >= 30)], "ПОСЛЕ РОСТА ≥30% ЗА 30 ДНЕЙ", "AECD")
