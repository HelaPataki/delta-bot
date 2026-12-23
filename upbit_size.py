"""Размер Upbit-шорта: 0,5 / 1 / 1,5 / 2 слота. 2025 и 2026, −0,5%, пропуски 15%, 600 прогонов (те же номера прогонов у всех вариантов)."""
import io, contextlib, numpy as np, pandas as pd
src = open("combo_final_sim.py").read().split("cut = X[")[0].replace("if k == 1 and u + k", "if k >= 1 and u + k")
with contextlib.redirect_stdout(io.StringIO()): exec(src)
XX = {y: pd.read_csv(f"results/combo_final{y}_trades.csv") for y in (2025, 2026)}; print(XX[2026]["стратегия"].value_counts().to_dict())
U = [s for s in XX[2026]["стратегия"].unique() if "pbit" in s.lower() or "апбит" in s.lower()][0]
for y, x in XX.items(): z = x[x["стратегия"] == U]; r = z.r; o = [((z["вход"] <= t) & (z["выход"] > t)).sum() for t in z["вход"]]; print(y, "сделок", len(z), "среднее", round(r.mean(), 1), "стопов", (r < -25).sum(), "худшие", sorted(r.round(0))[:4], "одновременно макс", max(o), "вместе с другой", sum(i > 1 for i in o))
B = {}
for w in (1, .5, 1.5, 2):
    K[U] = w; o = []
    for y in XX:
        e = np.array([sim(XX[y], i, .15)[:2] for i in range(600)]); B.setdefault(y, e[:, 0]); o.append(f"{y}: {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} худ {e[:,0].min():5,.0f} пр {np.median(e[:,1]):.0f}/{np.percentile(e[:,1],95):.0f}% лучше {np.mean(e[:,0]>B[y]):.0%}")
    print(f"Upbit {w} слота  " + " | ".join(o), flush=True)
