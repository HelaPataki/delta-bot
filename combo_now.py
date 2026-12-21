"""Сложный процент за 2026 — связка КАК СЕЙЧАС В БОЮ (21.12.2026, просьба Анастасии).
Отличия от combo_all2026.py:
  шорт по новостям — 0,25 слота (1/16 депозита ×2), шорт фандинг+OI — 0,5 слота и без монет с выплатой раз в 8 ч,
  делистинг — 0,5 слота (не больше 2); у новостей и делистинга — фандинг с пропуском выплат ≤ −0,3% (где есть архив).
Остальное как в combo_all2026.py: $100, ×2, резерв $10, слоты по весу, 500 случайных порядков одновременных сигналов.
"""
import numpy as np
import pandas as pd

src = open("combo_all2026.py").read().split('if __name__ == "__main__":')[0]
exec(src)
K.update({"новости": 0.25, "шорт": 0.5, "делистинг": 0.5})

A = load()
# фандинг с пропуском для новостей и делистинга
F = pd.read_csv("results/news_hist/funding_news_delist.csv")
adj = F.set_index(["стратегия", "монета", "вход"])["с пропуском"] - F.set_index(["стратегия", "монета", "вход"])["r"]
key = list(zip(A["стратегия"], A["монета"], A["вход"]))
A["r"] = A["r"] + pd.Series([adj.get(k, 0.0) for k in key], index=A.index).fillna(0)
# шорт: без монет с интервалом 8 ч
S = pd.read_csv("results/short_feat/short_feat_all.csv.gz")
S8 = S[S["интервал выплат ч"] >= 8]
by = {m: g["вход"].to_numpy() for m, g in S8.groupby("symbol")}
before = (A["стратегия"] == "шорт").sum()
is8 = np.array([st == "шорт" and m in by and (np.abs(by[m] - v) < 3 * H).any() for st, m, v in zip(A["стратегия"], A["монета"], A["вход"])])
A = A[~is8]
print("шорт: было", before, "осталось", (A["стратегия"] == "шорт").sum())

N = 500
R = [sim(A, s) for s in range(N)]
e = np.array([r[0] for r in R]); d = np.array([r[1] for r in R])
order = np.argsort(e)
L = [__doc__.strip(), "", A.groupby("стратегия").r.agg(["size", "mean", "median"]).round(2).to_markdown(), "",
     f"| худший | 5% | медиана | среднее | 95% | лучший | просадка медиана | просадка худшая |", "|---|---|---|---|---|---|---|---|",
     f"| ${e.min():,.0f} | ${np.percentile(e, 5):,.0f} | **${np.median(e):,.0f}** | ${e.mean():,.0f} | ${np.percentile(e, 95):,.0f} | ${e.max():,.0f} | "
     f"{np.median(d):.0f}% | {d.max():.0f}% |", "",
     "Вклад (медианный порядок): " + str({k: round(v) for k, v in sorted(R[order[N // 2]][2].items(), key=lambda x: -x[1])}),
     "Вклад (худший порядок): " + str({k: round(v) for k, v in sorted(R[order[0]][2].items(), key=lambda x: -x[1])})]
open("results/combo_now_summary.md", "w").write("\n".join(L))
print("\n".join(L))
