"""
Шорт «фандинг + OI» и плата за фандинг (09.12.2026, после IOTX: Binance перевёл монету на выплаты каждый час, −0,9%/ч).

Берём все сделки живого варианта (проверка раз в 4 ч) из results/short_tf (2025-01 — 2026-11, фандинг там уже вычтен).
Проверяем правила:
  ВХОД: не входить, если последняя выплата перед входом ≤ X % в ЧАС (ставка / интервал выплат);
  ВЫХОД: выйти за минуту до выплаты, если ставка этой выплаты ≤ X % в час (в живом боте ставка известна заранее —
         premiumIndex; здесь берём фактическую выплаченную, она близка к последней предсказанной).
Цены — минутные свечи архива Binance; стоп +4,3%, тейк −7,74%, 24 ч, комиссия 0,1%.
"""

import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import delta_tf as DT
import short_tf as ST

OUT = "results/short_fund_exit"
MIN = 60_000
STOP, TAKE, FEE = 4.3, 7.74, 0.1
THR_IN = [None, -0.1, -0.2, -0.3, -0.5]       # % в час
THR_OUT = [None, -0.1, -0.2, -0.3, -0.5]


def run(sym, g):
    F = ST.funding(sym)
    if F is None:
        return []
    ft, fr, fh = F.t.to_numpy(), F.rate.to_numpy() * 100, F.hours.where(F.hours > 0, 8).to_numpy()
    fph = fr / fh                                         # % в час
    out = []
    for _, r in g.iterrows():
        t_in = int(r["вход"])
        m = DT.mins(sym, t_in, t_in + 24 * 3_600_000 + MIN)
        if m is None or len(m) < 10:
            continue
        t, o, h, l, c = (m[x].to_numpy() for x in ("t", "o", "h", "l", "c"))
        e = o[0]
        prev = np.nonzero(ft <= t_in)[0]
        last_in = fph[prev[-1]] if len(prev) else 0.0
        for thr in THR_OUT:
            sl, tp = e * (1 + STOP / 100), e * (1 - TAKE / 100)
            res, k_end, why = None, len(t) - 1, "время"
            pays = [(i, ft[i]) for i in np.nonzero((ft > t_in) & (ft <= t[-1] + MIN))[0]]
            fund = 0.0
            j = 0
            for k in range(len(t)):
                while j < len(pays) and pays[j][1] <= t[k]:          # выплата в начале этой минуты
                    i = pays[j][0]
                    if thr is not None and fph[i] <= thr:            # выходим минутой раньше, плату не платим
                        res, k_end, why = (1 - c[k - 1] / e) * 100 if k else 0.0, k - 1, "фандинг"
                        break
                    fund += fr[i]
                    j += 1
                if res is not None:
                    break
                if h[k] >= sl:
                    res, k_end, why = -STOP, k, "стоп"
                    break
                if l[k] <= tp:
                    res, k_end, why = TAKE, k, "тейк"
                    break
            if res is None:
                res = (1 - c[-1] / e) * 100
            out.append({"symbol": sym, "вход": t_in, "год": r["год"], "выход по": thr, "последняя ставка %/ч": round(last_in, 3),
                        "цена %": round(res, 3), "фандинг %": round(fund, 3), "итог %": round(res + fund - FEE, 3),
                        "причина": why, "часов": round((t[max(k_end, 0)] - t_in) / 3.6e6 + 1 / 60, 2)})
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    d = pd.read_csv("results/short_tf/short_tf_all.csv.gz")
    d = d[d.tf == "4 ч"]
    rows = []
    with ThreadPoolExecutor(8) as ex:
        for part in ex.map(lambda kv: run(*kv), list(d.groupby("symbol"))):
            rows += part
    a = pd.DataFrame(rows)
    a.to_csv(f"{OUT}/short_fund_exit_all.csv.gz", index=False)
    a["выход по"] = a["выход по"].fillna(0)
    L = [open(__file__).read().split('"""')[1].strip(), ""]
    base = a[a["выход по"] == 0]
    L.append(f"Сделок: {len(base)}. Без правил: средний итог {base['итог %'].mean():+.2f}% (цена {base['цена %'].mean():+.2f}, "
             f"фандинг {base['фандинг %'].mean():+.2f}, комиссия −0,10), сумма {base['итог %'].sum():+.0f}%.")
    L.append("\n## Какую плату платили: сделки по последней ставке перед входом (без правил)\n")
    b = base.assign(гр=pd.cut(base["последняя ставка %/ч"], [-99, -0.5, -0.3, -0.2, -0.1, -0.05, 99]))
    L.append(b.groupby("гр", observed=True).agg(сделок=("итог %", "size"), итог=("итог %", "mean"), цена=("цена %", "mean"),
                                                 фандинг=("фандинг %", "mean")).round(2).to_markdown())
    L.append("\n## Правила (средний итог на сделку и сумма; 2025 / 2026)\n")
    res = []
    for thr_in in THR_IN:
        for thr_out in [0] + [x for x in THR_OUT if x]:
            x = a[a["выход по"] == thr_out]
            if thr_in is not None:
                x = x[x["последняя ставка %/ч"] > thr_in]
            res.append({"не входить, если ставка ≤ %/ч": thr_in or "—", "выйти до выплаты ≤ %/ч": thr_out or "—",
                        "сделок": len(x), "средний %": round(x["итог %"].mean(), 2), "сумма %": round(x["итог %"].sum()),
                        "фандинг %": round(x["фандинг %"].mean(), 2), "в плюсе": f"{(x['итог %'] > 0).mean():.0%}",
                        "2025": round(x[x["год"] == 2025]["итог %"].sum()), "2026": round(x[x["год"] == 2026]["итог %"].sum())})
    L.append(pd.DataFrame(res).to_markdown(index=False))
    open(f"{OUT}/short_fund_exit_summary.md", "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
