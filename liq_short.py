"""Шорт после выноса шортов (16.12.2026): лонг после такого часа устойчиво теряет (13 недель из 16) — значит,
вынос шортов чаще означает вершину. Проверяем зеркальную сделку — ШОРТ — со своими стопами.

ДАННЫЕ: results/pre_liq/raw (Coinalyze 1h, Binance, с 01.09.2026). СИГНАЛ как в liq_trade: ликвидации шортов за час
  ≥ ×K среднего часа за 10 дней и ≥ $X; у монеты не чаще раза в сутки.
СДЕЛКА: шорт с открытия часа t+1. Стоп 10/15/20/30%, тейк нет/10/20%, держать 24/72/168 ч. Комиссия 0,1%.
  Стоп и тейк в одной свече — стоп. Фандинг не учтён.
КОНТРОЛЬ: тот же шорт из часов без выноса шортов (×<1,5) с таким же ходом цены за час t (корзины по 1%).
"""
import numpy as np
import pandas as pd

DIR = "results/pre_liq"
H = 3600
FEE = 0.1
VARS = [(st, tk, hold) for hold in (24, 72, 168) for st in (10, 15, 20, 30) for tk in (0, 10, 20)]


def short(o, h, l, i, st, tk, hold):
    e = o[i + 1]
    j1 = min(i + 1 + hold, len(o) - 1)
    hi, lo = h[i + 1:j1], l[i + 1:j1]
    s_hit = np.nonzero(hi >= e * (1 + st / 100))[0]
    t_hit = np.nonzero(lo <= e * (1 - tk / 100))[0] if tk else np.array([], int)
    s0 = s_hit[0] if len(s_hit) else 10**9
    t0 = t_hit[0] if len(t_hit) else 10**9
    if s0 == 10**9 and t0 == 10**9:
        return (1 - o[j1] / e) * 100 - FEE
    return -st - FEE if s0 <= t0 else tk - FEE


def main():
    px = pd.read_csv(f"{DIR}/raw/px.csv.gz")
    lq = pd.read_csv(f"{DIR}/raw/liq.csv.gz")
    lq = dict(tuple(lq.groupby("symbol")))
    sig, ctl = [], []
    for s, p in px.groupby("symbol"):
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
        r24 = (c / np.roll(c, 24) - 1) * 100
        last = -10**9
        for i in range(240, len(o) - 169):
            if ratio[i] >= 2 and ls[i] >= 20_000 and i - last >= 24:
                last = i
                rec = {"symbol": s, "t": int(full[i]), "×": ratio[i], "шортов $": ls[i], "ход часа %": r1[i],
                       "ход 24ч %": r24[i], "тип": 1}
            elif (np.isnan(ratio[i]) or ratio[i] < 1.5) and i % 24 == 0:
                rec = {"symbol": s, "t": int(full[i]), "ход часа %": r1[i], "ход 24ч %": r24[i], "тип": 0}
            else:
                continue
            for st, tk, hold in VARS:
                rec[f"с{st} т{tk} {hold}ч"] = short(o, h, l, i, st, tk, hold)
            (sig if rec["тип"] else ctl).append(rec)
    S, C = pd.DataFrame(sig), pd.DataFrame(ctl)
    S.to_csv(f"{DIR}/liq_short_signals.csv.gz", index=False)
    bins = [-1000] + list(range(-10, 21)) + [1000]
    S["b"], C["b"] = pd.cut(S["ход часа %"], bins), pd.cut(C["ход часа %"], bins)
    cols = [f"с{st} т{tk} {hold}ч" for st, tk, hold in VARS]
    w = S["b"].value_counts(normalize=True)
    cm = C.groupby("b", observed=True)[cols].mean()
    ww = w.reindex(cm.index).fillna(0)
    cw = cm.mul(ww, axis=0).sum() / ww.sum()
    S["нед"] = pd.to_datetime(S.t, unit="s").dt.strftime("%m-%W")
    tab = []
    for c in cols:
        x = S[c]
        wk = S.groupby("нед")[c].mean()
        tab.append({"вариант": c, "сигнал": f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%})",
                    "контроль": round(cw[c], 2), "разница": round(x.mean() - cw[c], 2),
                    "недель в плюсе": f"{(wk > 0).sum()}/{len(wk)}"})
    t = pd.DataFrame(tab)
    md = [__doc__, f"\nСигналов: {len(S)} (монет {S.symbol.nunique()}), контрольных часов {len(C)}.\n",
          "Шорт, % с комиссией: среднее / медиана (в плюсе).\n", t.sort_values("разница", ascending=False).to_markdown(index=False)]
    best = t.sort_values("разница", ascending=False).iloc[0]["вариант"]
    md.append(f"\n## Лучший вариант «{best}» — по силе сигнала и по тому, сколько монета уже выросла\n")
    rows = []
    for lab, m in [("×2+ и $20k+ (все)", S.index == S.index),
                   ("×5+", S["×"] >= 5), ("$100k+", S["шортов $"] >= 100_000),
                   ("рост за 24ч < 10%", S["ход 24ч %"] < 10), ("рост за 24ч 10–30%", S["ход 24ч %"].between(10, 30)),
                   ("рост за 24ч ≥ 30%", S["ход 24ч %"] >= 30), ("ход часа ≥ 5%", S["ход часа %"] >= 5)]:
        g = S[m][best]
        rows.append({"группа": lab, "сигналов": len(g), "среднее": round(g.mean(), 2), "медиана": round(g.median(), 2),
                     "в плюсе": f"{(g > 0).mean():.0%}"})
    md.append(pd.DataFrame(rows).to_markdown(index=False))
    md.append("\nПо неделям: " + ", ".join(f"{k}: {v:+.1f}" for k, v in S.groupby("нед")[best].mean().items()))
    open(f"{DIR}/liq_short_summary.md", "w").write("\n".join(md))
    print("\n".join(md[1:]))


if __name__ == "__main__":
    main()
