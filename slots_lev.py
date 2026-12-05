"""
Слоты и плечо (05.12.2026): как снизить просадку связки при том же доходе. Считается локально из готовых
сделок oos2 (родные выходы, без новых загрузок). Варианты: 2–6 общих слотов (позиция = депозит / слоты × плечо),
L3 на x2 или x1; шорт, дельта-лонг, листинг — x2. Сигналы по очереди, слот занят до выхода, одна монета — одна сделка.
Периоды: 2023–2024 (только L3 + листинг), 2025 и 2026 (все 4 стратегии).
"""
import numpy as np
import pandas as pd

import oos2 as O

DAY = 24 * 3600 * 1000


def sim(x, slots, lev_l3, start):
    x = x.dropna(subset=["родной итог %", "родной выход"]).sort_values("вход")
    eq, open_, busy, taken, peak, mdd, curve = 100.0, [], set(), 0, 100.0, 0.0, []

    def close_upto(tt):
        nonlocal eq, peak, mdd
        for o in sorted([o for o in open_ if o[0] <= tt]):
            eq += o[3] * o[4] * o[2] / 100
            busy.discard(o[1])
            open_.remove(o)
            peak = max(peak, eq)
            mdd = max(mdd, (1 - eq / peak) * 100)
            curve.append((o[0], eq))

    for tt, sym, s, pnl, ex in zip(x["вход"], x["монета"], x["стратегия"], x["родной итог %"], x["родной выход"]):
        close_upto(tt)
        if len(open_) >= slots or sym in busy or eq <= 1:
            continue
        open_.append((ex, sym, pnl, eq / slots, lev_l3 if s == "L3" else 2))
        busy.add(sym)
        taken += 1
    close_upto(10**15)
    cv = pd.DataFrame(curve, columns=["t", "eq"])
    cv["m"] = pd.to_datetime(cv.t, unit="ms").dt.to_period("M")
    me = cv.groupby("m").eq.last()
    me = me.reindex(pd.period_range(pd.Timestamp(start).to_period("M"), me.index.max(), freq="M")).ffill().fillna(100)
    mret = me.pct_change().fillna(me.iloc[0] / 100 - 1) * 100
    days = max(1, (cv.t.max() - pd.Timestamp(start).value // 10**6) / DAY)
    return {"сделок": taken, "$100 → $": round(eq), "≈ % в день": round(((eq / 100) ** (1 / days) - 1) * 100, 2),
            "макс. просадка %": round(mdd, 1), "худший месяц %": round(mret.min(), 1),
            "месяцев в плюсе": f"{(mret > 0).sum()} из {len(mret)}",
            "доход / просадка": round(np.log(eq / 100) / max(mdd, 1) * 100, 2)}


def main():
    d = pd.read_csv("results/oos2/oos2_signals.csv.gz")
    rows = []
    for per, a, b in O.PERIODS:
        x = d[d["период"] == per]
        for slots in (2, 3, 4, 5, 6):
            for lev in (2, 1):
                rows.append({"период": per, "слотов": slots, "плечо L3": f"x{lev}", **sim(x, slots, lev, a)})
    T = pd.DataFrame(rows)
    L = ["# Слоты и плечо L3: доход против просадки", "", __doc__.strip(), "",
         "«доход / просадка» — ln(итог) / макс. просадка × 100: чем больше, тем больше дохода на каждый % просадки.", "",
         T.to_markdown(index=False), ""]
    with open("results/slots_lev_summary.md", "w") as f:
        f.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
