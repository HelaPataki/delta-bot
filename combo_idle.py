"""
Загрузить простаивающие слоты (05.12.2026): 4 бота + шорт на сползании (slide_trade, правило А) и/или
парный трейдинг (pairs2, лучший вариант: корр ≥ 0,6, Z 2,5, стоп 10, оборот ≥ $20M). Локально из готовых сделок.
4 общих слота, позиция = депозит / 4 × x2 (пара — тоже один слот: результат в % объёма обеих ног × 2).
Каждой добавке — не больше 1 (или 2) слотов. Сигналы по очереди; если места нет — пропуск.
Боты — сделки oos2 (2023–24: только L3 + листинг; 2025, 2026: все 4). Пары есть только с 2024 года.
Сползание: фандинг в тесте не учтён (у шорта на падающих монетах обычно небольшой плюс/минус).
"""
import numpy as np
import pandas as pd

H = 3600 * 1000
PERIODS = (("2023–2024", "2023-01-01", "2025-01-01"), ("2025", "2025-01-01", "2026-01-01"),
           ("2026", "2026-01-01", "2027-01-01"))


def sim(x, start, caps, slots=4):
    x = x.sort_values("вход")
    eq, open_, busy, taken, peak, mdd, curve = 100.0, [], set(), {}, 100.0, 0.0, []

    def close_upto(tt):
        nonlocal eq, peak, mdd
        for o in sorted([o for o in open_ if o[0] <= tt], key=lambda z: z[0]):
            eq += o[3] * 2 * o[2] / 100
            for s_ in o[1]:
                busy.discard(s_)
            open_.remove(o)
            peak = max(peak, eq)
            mdd = max(mdd, (1 - eq / peak) * 100)
            curve.append((o[0], eq))

    for tt, sym, s, p, ex in zip(x["вход"], x["монета"], x["стратегия"], x["итог"], x["выход"]):
        close_upto(tt)
        coins = tuple(sym.split("/"))
        if len(open_) >= slots or any(c in busy for c in coins) or eq <= 1:
            continue
        if s in caps and sum(o[4] == s for o in open_) >= caps[s]:
            continue
        open_.append((ex, coins, p, eq / slots, s))
        busy.update(coins)
        taken[s] = taken.get(s, 0) + 1
    close_upto(10**15)
    cv = pd.DataFrame(curve, columns=["t", "eq"])
    cv["m"] = pd.to_datetime(cv.t, unit="ms").dt.to_period("M")
    me = cv.groupby("m").eq.last()
    me = me.reindex(pd.period_range(pd.Timestamp(start).to_period("M"), me.index.max(), freq="M")).ffill().fillna(100)
    mret = me.pct_change().fillna(me.iloc[0] / 100 - 1) * 100
    days = max(1, (cv.t.max() - pd.Timestamp(start).value // 10**6) / 864e5)
    return {"сделок": " / ".join(f"{k} {v}" for k, v in sorted(taken.items())), "$100 → $": round(eq),
            "≈ % в день": round(((eq / 100) ** (1 / days) - 1) * 100, 2), "макс. просадка %": round(mdd, 1),
            "худший месяц %": round(mret.min(), 1), "месяцев в плюсе": f"{(mret > 0).sum()} из {len(mret)}"}


def main():
    b = pd.read_csv("results/oos2/oos2_signals.csv.gz").rename(columns={"родной итог %": "итог", "родной выход": "выход"})
    bots = b[["стратегия", "монета", "вход", "итог", "выход"]].dropna()
    s = pd.read_csv("results/slide_trade/slide_trades.csv.gz")
    s = s[s["правило"] == "А"]
    slide = {v: pd.DataFrame({"стратегия": "сползание", "монета": g["symbol"], "вход": g["вход"], "итог": g["pnl"],
                              "выход": g["выход"]}) for v, g in s.groupby("вариант") if v in ("10/15/3", "10/15/5", "10/15/7")}
    p = pd.read_csv("results/pairs2/pairs2_trades_best.csv.gz")
    pairs = pd.DataFrame({"стратегия": "пары", "монета": p["A"] + "/" + p["B"], "вход": p["t"], "итог": p["итог %"],
                          "выход": p["t"] + p["часов"] * H})
    rows = []
    for per, a, z in PERIODS:
        ta, tb = pd.Timestamp(a).value // 10**6, pd.Timestamp(z).value // 10**6
        cut = lambda d: d[(d["вход"] >= ta) & (d["вход"] < tb)]
        bx = cut(bots)
        rows.append({"период": per, "вариант": "4 бота (сейчас)", **sim(bx, a, {})})
        for v, sd in slide.items():
            for cap in (1, 2):
                rows.append({"период": per, "вариант": f"+ сползание {v}, ≤ {cap}",
                             **sim(pd.concat([bx, cut(sd)]), a, {"сползание": cap})})
        rows.append({"период": per, "вариант": "+ пары, ≤ 1", **sim(pd.concat([bx, cut(pairs)]), a, {"пары": 1})})
        rows.append({"период": per, "вариант": "+ пары, ≤ 2", **sim(pd.concat([bx, cut(pairs)]), a, {"пары": 2})})
        for v in ("10/15/5", "10/15/7"):
            rows.append({"период": per, "вариант": f"+ сползание {v} ≤ 1 + пары ≤ 1",
                         **sim(pd.concat([bx, cut(slide[v]), cut(pairs)]), a, {"сползание": 1, "пары": 1})})
    T = pd.DataFrame(rows)
    stand = []
    for per, a, z in PERIODS:
        ta, tb = pd.Timestamp(a).value // 10**6, pd.Timestamp(z).value // 10**6
        for v, sd in slide.items():
            x = sd[(sd["вход"] >= ta) & (sd["вход"] < tb)]
            stand.append({"период": per, "стратегия": f"сползание {v}", "сделок": len(x), "ср. %": round(x["итог"].mean(), 2)})
        x = pairs[(pairs["вход"] >= ta) & (pairs["вход"] < tb)]
        stand.append({"период": per, "стратегия": "пары", "сделок": len(x), "ср. %": round(x["итог"].mean(), 2)})
    L = ["# Простаивающие слоты: 4 бота + сползание / пары", "", __doc__.strip(), "",
         "## Сами добавки: средний итог сделки, % (без плеча)", "", pd.DataFrame(stand).to_markdown(index=False), "",
         "## Связка: $100, 4 общих слота, x2", "", T.to_markdown(index=False), ""]
    with open("results/combo_idle_summary.md", "w") as f:
        f.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
