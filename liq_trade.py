"""Сделка по «выносу шортов» (16.12.2026, продолжение pre_liq): лонг после часа, где ликвидации шортов ≥ ×K от
среднего часа за 10 дней и ≥ $X. Перед пампом такой час встречается в 3,5 раза чаще обычного — вопрос, даёт ли деньги.

ДАННЫЕ: Coinalyze 1h (Binance): цена, ликвидации; с 01.09.2026 (сырые данные сохраняем в results/pre_liq/raw).
СИГНАЛ: в часе t ликвидации шортов ≥ ×K среднего часа за 10 дней и ≥ $X; у монеты не чаще раза в сутки.
СДЕЛКА: лонг с открытия часа t+1. Выход через 24 / 72 ч; стопы 10 / 20%; тейки нет / 20 / 30%. Комиссия 0,1%,
  фандинг не учтён. Стоп и тейк в одной свече — стоп.
КОНТРОЛЬ (отделить ликвидации от простой волатильности): те же сделки из часов БЕЗ всплеска ликвидаций шортов
  (×< 1,5), но с таким же ходом цены за час t (корзины по 1%), взвешенные как сигналы. Если контроль даёт столько же —
  ликвидации ничего не добавляют.
"""
import os

import numpy as np
import pandas as pd

from pre_liq import cz
import history as Hst
import tradfi

OUT = "results/pre_liq"
H = 3600
FEE = 0.1
VARS = [(st, tk, hold) for hold in (24, 72) for st in (10, 20) for tk in (0, 20, 30)]


def trade(o, h, l, c, i, st, tk, hold):
    e = o[i + 1]
    for j in range(i + 1, min(i + 1 + hold, len(o))):
        if l[j] <= e * (1 - st / 100):
            return -st - FEE
        if tk and h[j] >= e * (1 + tk / 100):
            return tk - FEE
    j = min(i + 1 + hold, len(o) - 1)
    return (o[j] / e - 1) * 100 - FEE


def main():
    os.makedirs(f"{OUT}/raw", exist_ok=True)
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI]
    px = cz("ohlcv-history", syms, {"o": "o", "h": "h", "l": "l", "c": "c", "v": "v"})
    lq = cz("liquidation-history", list(px), {"l": "ll", "s": "ls"})
    pd.concat([p.assign(symbol=s) for s, p in px.items()]).to_csv(f"{OUT}/raw/px.csv.gz", index=False)
    pd.concat([q.assign(symbol=s) for s, q in lq.items()]).to_csv(f"{OUT}/raw/liq.csv.gz", index=False)
    sig, ctl = [], []
    for s, p in px.items():
        if s not in lq or len(p) < 24 * 30:
            continue
        p = p.set_index("t").sort_index()
        full = pd.RangeIndex(int(p.index.min()), int(p.index.max()) + H, H)
        p = p.reindex(full).ffill()
        q = lq[s].set_index("t").reindex(full).fillna(0)
        ls = q.ls.values
        base = pd.Series(ls).shift(1).rolling(240).mean().values
        ratio = ls / np.where(base > 0, base, np.nan)
        o, h, l, c = p.o.values, p.h.values, p.l.values, p.c.values
        r1 = (c / o - 1) * 100
        last = -10**9
        for i in range(240, len(o) - 73):
            rec = None
            if ratio[i] >= 2 and ls[i] >= 20_000 and i - last >= 24:
                last = i
                rec = {"symbol": s, "t": int(full[i]), "×": round(ratio[i], 1), "шортов $": round(ls[i]),
                       "ход часа %": round(r1[i], 2), "тип": "сигнал"}
            elif (np.isnan(ratio[i]) or ratio[i] < 1.5) and i % 24 == 0:
                rec = {"symbol": s, "t": int(full[i]), "ход часа %": round(r1[i], 2), "тип": "контроль"}
            if rec is None:
                continue
            for st, tk, hold in VARS:
                rec[f"с{st} т{tk} {hold}ч"] = round(trade(o, h, l, c, i, st, tk, hold), 2)
            (sig if rec["тип"] == "сигнал" else ctl).append(rec)
    S, C = pd.DataFrame(sig), pd.DataFrame(ctl)
    S.to_csv(f"{OUT}/liq_trade_signals.csv.gz", index=False)
    bins = list(range(-10, 21)) + [1000]
    S["b"] = pd.cut(S["ход часа %"], [-1000] + bins)
    C["b"] = pd.cut(C["ход часа %"], [-1000] + bins)
    cols = [f"с{st} т{tk} {hold}ч" for st, tk, hold in VARS]
    w = S["b"].value_counts(normalize=True)
    cm = C.groupby("b", observed=True)[cols].mean()
    cw = cm.mul(w.reindex(cm.index).fillna(0), axis=0).sum() / w.reindex(cm.index).fillna(0).sum()
    md = [__doc__, f"\nСигналов: {len(S)} (монет {S.symbol.nunique()}); контрольных часов: {len(C)}\n",
          "Лонг, % с комиссией: среднее / медиана (в плюсе). Контроль — те же сделки без выноса шортов при том же ходе часа.\n"]
    tab = []
    for c in cols:
        x = S[c]
        tab.append({"вариант": c, "сигнал": f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%})",
                    "контроль": f"{cw[c]:+.2f}", "разница": f"{x.mean() - cw[c]:+.2f}"})
    md.append(pd.DataFrame(tab).to_markdown(index=False))
    for k, X in ((3, 20_000), (5, 20_000), (2, 50_000), (3, 100_000)):
        g = S[(S["×"] >= k) & (S["шортов $"] >= X)]
        md.append(f"\nСтроже ×{k} и ≥ ${X:,}: {len(g)} сигналов; с20 т30 72ч: {g['с20 т30 72ч'].mean():+.2f}% "
                  f"(в плюсе {(g['с20 т30 72ч'] > 0).mean():.0%}); с10 т0 24ч: {g['с10 т0 24ч'].mean():+.2f}%")
    S["нед"] = pd.to_datetime(S.t, unit="s").dt.strftime("%m-%W")
    md.append("\nПо неделям (с20 т30 72ч): " + ", ".join(f"{k}: {v:+.1f}" for k, v in S.groupby("нед")["с20 т30 72ч"].mean().items()))
    open(f"{OUT}/liq_trade_summary.md", "w").write("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
