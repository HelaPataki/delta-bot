import sys; sys.argv = ["x"]; sys.path.insert(0, ".")
import pandas as pd, early3 as X
d, E = X.base("results/slide26/all.csv.gz", 2026, 2026, 1.2, 0.); E = E[E.t >= pd.Timestamp("2026-11-30").value // 10**6]; E[["s", "t", "b14", "oi14", "ls", "imp"]].to_csv("results/quiet_check.csv", index=False); print(len(E), ((E.oi14 >= 0) & (E.ls < 1)).sum())
