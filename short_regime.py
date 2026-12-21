"""Шорт «фандинг + OI»: правило «включать/выключать по последним сделкам» на истории 2022–2026 (21.12.2026).

Все сигналы (живые и бумажные) считаются одинаково. Раз в неделю (понедельник 00:00 UTC) смотрим сделки, ЗАКРЫТЫЕ за
последние W дней: если стратегия на бумаге и средняя сделка ≥ ON% при числе сделок ≥ N — включаем; если в бою и средняя
< OFF% — выключаем. Деньги приносят только сделки, открытые, пока стратегия «в бою». Без заглядывания в будущее.
Данные: 2021-12 – 2024 results/y2021 (капа $10–400M), 2025-01 – 2026-09 results/short_tf (4 ч), 2026-10 – 12-20 results/short_recent.
"""
import itertools
import numpy as np
import pandas as pd

y = pd.read_csv("results/y2021/short_trades_all.csv.gz"); y = y[(y.mcap >= 10e6) & (y.mcap <= 400e6)]
a = pd.DataFrame({"in": pd.to_datetime(y.entry_time, unit="ms" if np.issubdtype(y.entry_time.dtype, np.number) else None),
                  "out": pd.to_datetime(y.exit_time, unit="ms" if np.issubdtype(y.exit_time.dtype, np.number) else None), "r": y.pnl_pct})
s = pd.read_csv("results/short_tf/short_tf_all.csv.gz"); s = s[s.tf == "4 ч"]
b = pd.DataFrame({"in": pd.to_datetime(s["вход"], unit="ms"), "out": pd.to_datetime(s["выход"], unit="ms"), "r": s["итог %"]})
b = b[b["in"] < "2026-10-01"]
r = pd.read_csv("results/short_recent/short_recent_all.csv.gz")
c = pd.DataFrame({"in": pd.to_datetime(r["вход"], unit="ms"), "out": pd.to_datetime(r["выход"], unit="ms"), "r": r["итог %"]})
T = pd.concat([a, b, c]).sort_values("in").reset_index(drop=True)
T["in"] = T["in"].dt.tz_localize(None) if T["in"].dt.tz is not None else T["in"]
weeks = pd.date_range("2022-01-03", "2026-12-21", freq="W-MON")


def run(W, ON, OFF, N, start_on):
    state, live = start_on, np.zeros(len(T), bool)
    flips = 0
    for i, w in enumerate(weeks):
        done = T[(T.out <= w) & (T.out > w - pd.Timedelta(days=W))]
        m, n = (done.r.mean() if len(done) else np.nan), len(done)
        if not state and n >= N and m >= ON:
            state, flips = True, flips + 1
        elif state and n >= min(N, 10) and m < OFF:
            state, flips = False, flips + 1
        nxt = weeks[i + 1] if i + 1 < len(weeks) else pd.Timestamp("2027-01-01")
        live |= (T["in"] >= w) & (T["in"] < nxt) & state
    return live, flips


L = [__doc__.strip(), ""]
Y = T["in"].dt.year
base = T.groupby(Y).r.agg(["size", "mean", "sum"]).round(2)
L += ["## Всегда включён", "", base.to_markdown(), f"\nВсего: {len(T)} сделок, сумма {T.r.sum():+.0f}%, средняя {T.r.mean():+.2f}%", ""]
rows = []
for W, ON, OFF, N in itertools.product((30, 60, 90), (0.3, 0.5, 1.0), (0.0, -0.3), (20, 40)):
    live, fl = run(W, ON, OFF, N, start_on=True)
    X = T[live]
    yr = X.groupby(X["in"].dt.year).r.sum()
    rows.append({"окно дн": W, "вкл ≥ %": ON, "выкл < %": OFF, "мин сделок": N, "сделок в бою": len(X),
                 "средняя %": round(X.r.mean(), 2), "сумма %": round(X.r.sum()), "переключений": fl,
                 **{str(k): round(yr.get(k, 0)) for k in range(2022, 2027)},
                 "окт–дек 2026": round(X[X["in"] >= "2026-10-01"].r.sum(), 1)})
R = pd.DataFrame(rows).sort_values("сумма %", ascending=False)
L += ["## Правила (стартуем «в бою»; сумма % по сделкам в бою)", "", R.to_markdown(index=False), ""]
best = R.iloc[0]
L += [f"Для сравнения «всегда включён»: сумма {T.r.sum():+.0f}%, по годам " +
      ", ".join(f"{k}: {v:+.0f}" for k, v in T.groupby(Y).r.sum().items()) +
      f", окт–дек 2026: {T[T['in'] >= '2026-10-01'].r.sum():+.1f}"]
# журнал переключений для правила 60/0.5/0/40
live, _ = run(60, 0.5, 0.0, 40, True)
st, log = None, []
for w in weeks:
    on = bool(((T["in"] >= w) & (T["in"] < w + pd.Timedelta(days=7)) & live).any()) or None
open("results/short_regime_summary.md", "w").write("\n".join(L))
print("\n".join(L))
