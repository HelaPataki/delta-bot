"""Шорт после выноса шортов — проверка на дневных данных 2025–2026 (16.12.2026).

Часовая проверка (liq_short.py, сен–дек 2026): шорт после часа с ликвидациями шортов ≥ ×2 нормы обгоняет контроль на
~1,5–2%, но это 3,5 месяца падающего рынка. Здесь — дневные данные Coinalyze (Binance) с 01.01.2025: целый 2025 год
с ростом и падением.
СИГНАЛ (день d): ликвидации шортов за день ≥ ×K среднего дня за 10 дней до этого и ≥ $X; у монеты не чаще раза в 3 дня.
СДЕЛКА: шорт с открытия дня d+1; стоп 15/30%, тейк нет/10/20%, держать 3/7 дней; дневные свечи — если стоп и тейк
  в один день, считаем стоп (осторожно). Комиссия 0,1%, фандинг не учтён.
КОНТРОЛЬ: тот же шорт из дней без выноса шортов (×<1,5) с таким же ходом цены за день d (корзины по 2%).
По кварталам — чтобы видеть, держится ли в фазы роста рынка.
"""
import os

import numpy as np
import pandas as pd

import history as Hst
import pre_liq
import tradfi

OUT = "results/pre_liq"
D = 86400
FEE = 0.1
VARS = [(st, tk, hold) for hold in (3, 7) for st in (15, 30) for tk in (0, 10, 20)]


def short(o, h, l, i, st, tk, hold):
    e = o[i + 1]
    for j in range(i + 1, min(i + 1 + hold, len(o))):
        if h[j] >= e * (1 + st / 100):
            return -st - FEE
        if tk and l[j] <= e * (1 - tk / 100):
            return tk - FEE
    j = min(i + 1 + hold, len(o) - 1)
    return (1 - o[j] / e) * 100 - FEE


def main():
    pre_liq.FRM = int(pd.Timestamp("2024-12-01", tz="UTC").timestamp())
    import requests  # noqa: F401
    orig = pre_liq.cz

    def czd(endpoint, syms, rename):
        # тот же загрузчик, но интервал daily
        import time
        out = {}
        to = int(time.time())
        for i in range(0, len(syms), 10):
            batch = syms[i:i + 10]
            for _ in range(8):
                time.sleep(2.5)
                try:
                    r = __import__("requests").get(f"https://api.coinalyze.net/v1/{endpoint}", headers={"api_key": pre_liq.KEY},
                                                   timeout=60, params={"symbols": ",".join(f"{s}_PERP.A" for s in batch),
                                                                       "interval": "daily", "from": pre_liq.FRM, "to": to,
                                                                       "convert_to_usd": "true"})
                except Exception as e:  # noqa: BLE001
                    print("сеть", e)
                    time.sleep(10)
                    continue
                if r.status_code == 429:
                    time.sleep(float(r.headers.get("Retry-After", 30)) + 2)
                    continue
                if r.status_code != 200:
                    print(endpoint, r.status_code, r.text[:200])
                    break
                for it in r.json():
                    hh = pd.DataFrame(it.get("history") or [])
                    if len(hh):
                        out[it["symbol"].replace("_PERP.A", "")] = hh.rename(columns=rename)
                break
        return out
    del orig
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI]
    px = czd("ohlcv-history", syms, {})
    lq = czd("liquidation-history", list(px), {"l": "ll", "s": "ls"})
    os.makedirs(f"{OUT}/raw", exist_ok=True)
    pd.concat([p.assign(symbol=s) for s, p in px.items()]).to_csv(f"{OUT}/raw/px_daily.csv.gz", index=False)
    pd.concat([q.assign(symbol=s) for s, q in lq.items()]).to_csv(f"{OUT}/raw/liq_daily.csv.gz", index=False)
    sig, ctl = [], []
    for s, p in px.items():
        if s not in lq or len(p) < 40:
            continue
        p = p.set_index("t").sort_index()
        full = pd.RangeIndex(int(p.index.min()), int(p.index.max()) + D, D)
        p = p.reindex(full).ffill()
        q = lq[s].set_index("t").reindex(full).fillna(0)
        ls = q.ls.values
        base = pd.Series(ls).shift(1).rolling(10).mean().values
        ratio = ls / np.where(base > 0, base, np.nan)
        o, h, l, c = p.o.values, p.h.values, p.l.values, p.c.values
        r1 = (c / o - 1) * 100
        last = -10**9
        for i in range(10, len(o) - 8):
            if ratio[i] >= 2 and ls[i] >= 50_000 and i - last >= 3:
                last = i
                rec = {"symbol": s, "t": int(full[i]), "×": ratio[i], "шортов $": ls[i], "ход дня %": r1[i], "тип": 1}
            elif np.isnan(ratio[i]) or ratio[i] < 1.5:
                rec = {"symbol": s, "t": int(full[i]), "ход дня %": r1[i], "тип": 0}
            else:
                continue
            for st, tk, hold in VARS:
                rec[f"с{st} т{tk} {hold}д"] = round(short(o, h, l, i, st, tk, hold), 2)
            (sig if rec["тип"] else ctl).append(rec)
    S, C = pd.DataFrame(sig), pd.DataFrame(ctl)
    for X in (S, C):
        X["кв"] = pd.to_datetime(X.t, unit="s").dt.to_period("Q").astype(str)
    S = S[S.t >= pd.Timestamp("2025-01-01").timestamp()]
    C = C[C.t >= pd.Timestamp("2025-01-01").timestamp()]
    S.to_csv(f"{OUT}/liq_daily_signals.csv.gz", index=False)
    bins = [-1000] + list(range(-20, 42, 2)) + [1000]
    S["b"], C["b"] = pd.cut(S["ход дня %"], bins), pd.cut(C["ход дня %"], bins)
    cols = [f"с{st} т{tk} {hold}д" for st, tk, hold in VARS]
    md = [__doc__, f"\nСигналов: {len(S)} (монет {S.symbol.nunique()}); контрольных дней: {len(C)}\n"]

    def ctrl(Sx, Cx):
        w = Sx["b"].value_counts(normalize=True)
        cm = Cx.groupby("b", observed=True)[cols].mean()
        ww = w.reindex(cm.index).fillna(0)
        return cm.mul(ww, axis=0).sum() / ww.sum()
    cw = ctrl(S, C)
    tab = []
    for c in cols:
        x = S[c]
        tab.append({"вариант": c, "сигнал": f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%})",
                    "контроль": round(cw[c], 2), "разница": round(x.mean() - cw[c], 2)})
    md.append("## Все 2025–2026\n")
    md.append(pd.DataFrame(tab).sort_values("разница", ascending=False).to_markdown(index=False))
    md.append("\n## По кварталам: сигнал / контроль / разница (для каждого варианта стоп/тейк/срок)\n")
    rows = []
    for qv in sorted(S["кв"].unique()):
        Sq, Cq = S[S["кв"] == qv], C[C["кв"] == qv]
        cq = ctrl(Sq, Cq)
        row = {"квартал": qv, "сигналов": len(Sq)}
        for c in ("с30 т20 7д", "с15 т0 3д", "с30 т0 7д"):
            row[c] = f"{Sq[c].mean():+.1f} / {cq[c]:+.1f} / {Sq[c].mean() - cq[c]:+.1f}"
        rows.append(row)
    md.append(pd.DataFrame(rows).to_markdown(index=False))
    open(f"{OUT}/liq_daily_summary.md", "w").write("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
