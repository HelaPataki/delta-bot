"""
Шорт после выплаты сильно минусового фандинга — в связке с 4 ботами (07.12.2026). Локально из готовых данных.

СДЕЛКА (из funding_time): фандинг ≤ −0,3% / −0,5% / −1% в пересчёте на 8 ч (платят шорты). В момент выплаты
  (открытие 5m-свечи) — шорт, выход через 1 ч или 4 ч по рынку. Комиссия 0,1%.
  ФАНДИНГ ЗА ВРЕМЯ СДЕЛКИ ВЫЧТЕН: шорт сам платит следующие выплаты, если они выпали внутрь сделки
  (при часовом интервале — 3 выплаты за 4 ч). Берём реальные ставки этих выплат из того же архива.
СВЯЗКА: 4 общих слота, позиция = депозит / 4 × x2, сигналы по очереди, одна монета — одна сделка.
  Добавке — не больше 1 или 2 слотов. Боты — сделки oos2 (2023–24: только L3 + листинг; 2025, 2026: все 4).
"""
import numpy as np
import pandas as pd

import combo_idle as CI

H = 3600 * 1000


def trades():
    A = pd.read_csv("results/funding_time/funding_time_all.csv.gz",
                    usecols=["symbol", "t", "фандинг за выплату %", "фандинг на 8ч %", "интервал ч", "после 1ч",
                             "после 4ч", "после за платящих 1ч", "после за платящих 4ч"])
    A = A.sort_values(["symbol", "t"]).reset_index(drop=True)
    out = []
    for sym, g in A.groupby("symbol"):
        t = g.t.to_numpy()
        r = g["фандинг за выплату %"].to_numpy()
        cs = np.r_[0, np.cumsum(r)]
        for hold, col in ((1, "после за платящих 1ч"), (4, "после за платящих 4ч")):
            m = (g["фандинг на 8ч %"] <= -0.3).to_numpy()
            idx = np.where(m)[0]
            a = np.searchsorted(t, t[idx], side="right")
            b = np.searchsorted(t, t[idx] + hold * H, side="left")
            paid = cs[b] - cs[a]                       # сумма ставок внутри (T, T+hold): минус = шорт платит
            out.append(pd.DataFrame({"монета": sym, "вход": t[idx], "выход": t[idx] + hold * H, "держим ч": hold,
                                     "фандинг 8ч": g["фандинг на 8ч %"].to_numpy()[idx],
                                     "интервал ч": g["интервал ч"].to_numpy()[idx],
                                     "без фандинга": g[col].to_numpy()[idx], "фандинг в сделке": paid}))
    T = pd.concat(out, ignore_index=True)
    T["итог"] = T["без фандинга"] + T["фандинг в сделке"]
    return T


def main():
    T = trades()
    T["год"] = pd.to_datetime(T["вход"], unit="ms").dt.year
    rows = []
    for th in (-0.3, -0.5, -1.0):
        for hold in (1, 4):
            x = T[(T["фандинг 8ч"] <= th) & (T["держим ч"] == hold)]
            r = {"фандинг ≤": th, "держим ч": hold, "сделок": len(x),
                 "без фандинга %": round(x["без фандинга"].mean(), 2), "фандинг в сделке %": round(x["фандинг в сделке"].mean(), 2),
                 "итог %": round(x["итог"].mean(), 2), "в плюсе": f"{(x['итог'] > 0).mean() * 100:.0f}%"}
            for y in sorted(T["год"].unique()):
                r[str(y)] = round(x[x["год"] == y]["итог"].mean(), 2)
            rows.append(r)
    stand = pd.DataFrame(rows)

    b = pd.read_csv("results/oos2/oos2_signals.csv.gz").rename(columns={"родной итог %": "итог", "родной выход": "выход"})
    bots = b[["стратегия", "монета", "вход", "итог", "выход"]].dropna()
    rows = []
    for per, a, z in CI.PERIODS:
        ta, tb = pd.Timestamp(a).value // 10**6, pd.Timestamp(z).value // 10**6
        cut = lambda d: d[(d["вход"] >= ta) & (d["вход"] < tb)]
        bx = cut(bots)
        rows.append({"период": per, "вариант": "4 бота (сейчас)", **CI.sim(bx, a, {})})
        for th in (-0.3, -0.5, -1.0):
            for hold in (1, 4):
                f = T[(T["фандинг 8ч"] <= th) & (T["держим ч"] == hold)]
                f = cut(pd.DataFrame({"стратегия": "фандинг", "монета": f["монета"], "вход": f["вход"],
                                      "итог": f["итог"] - 0.0, "выход": f["выход"]}))
                for cap in (1, 2):
                    rows.append({"период": per, "вариант": f"+ фандинг ≤ {th}, {hold} ч, слотов ≤ {cap}",
                                 **CI.sim(pd.concat([bx, f]), a, {"фандинг": cap})})
                rows.append({"период": per, "вариант": f"только фандинг ≤ {th}, {hold} ч (4 слота)",
                             **CI.sim(f, a, {})})
    L = ["# Шорт после выплаты минусового фандинга + 4 бота", "", __doc__.strip(), "",
         "## Сама сделка: средний итог, % цены (без плеча), по годам — итог с фандингом", "",
         stand.to_markdown(index=False), "", "## Связка: $100, 4 общих слота, x2", "",
         pd.DataFrame(rows).to_markdown(index=False), ""]
    with open("results/funding_after_combo_summary.md", "w") as f:
        f.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
