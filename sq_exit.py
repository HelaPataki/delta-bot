"""«Сквиз»: выход — включение подвижного стопа × откат, на ВСЕХ событиях 2021–2026 (big_day/body_events, как в боевом правиле). 27.12.2026."""
import numpy as np, pandas as pd, wide_trail as W, sys
W.TR = {f"вкл{a} откат{c}": [(a, c)] for a in (15, 20, 25, 30, 35, 40, 45, 50, 60, 70, 80, 100) for c in (8, 10, 12, 15, 20, 25, 30)}; W.HV = {f"½ {a}": a for a in ("вкл50 откат10", "вкл50 откат20", "вкл50 откат15")}
if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    b = pd.read_csv("results/big_day/body_events.csv.gz"); b = b[(b["край"] == -1) & (b["вход"] == "по") & (b.x >= 10) & (b["об день"] >= 3) & (b.ls < .5)].reset_index(drop=True); T = pd.DataFrame({"стратегия": "кс", "монета": b.s, "вход": b.t, "y": b.y, "r0": b["с15 т0 14д"], "ls": b.ls, "i": b.index})
    with ProcessPoolExecutor(4) as x: R = [z for y in x.map(W.one, list(T.groupby("монета"))) for z in y]
    X = T.merge(pd.DataFrame(R), on="i", how="left"); X.to_csv("results/hold/sq_exit.csv.gz", index=False, float_format="%.6g"); print(len(X), X["пик30"].notna().mean())
