"""
Два точечных лонга (21.12.2026, на случай роста рынка; проверка на всех перпах, включая делистнутые).
ДАННЫЕ: дневные свечи USDT-перпов Binance 2020-09…2026-11 (без BTC/ETH, TradFi, стейблов); монета торгуется ≥ 30 дней,
  средний оборот за 7 дней ≥ $5M. Стоп и тейк в одной дневной свече — считаем стоп. Комиссия 0,1% за круг;
  фандинг лонга — примерно 0,03% в день держания (обычная ставка 0,01%/8 ч), у «сквиза» — по архиву ставок.
MODE=breakout — №2 «пробой максимума»: дневное закрытие выше максимума прошлых N дней (N = 30 / 60 / 90),
  до этого 10 дней пробоя не было. Вход: «сразу» — открытие следующего дня; «ретест» — условный ордер на уровне
  пробоя, ждём касания до 7 дней. Стоп 5 / 8 / 12%, тейк 2 или 3 риска, не дольше 20 дней.
MODE=squeeze — №4 «сквиз шортистов»: сумма фандинга за сутки ≤ −0,1% (толпа в шортах платит) и цена за день
  выросла ≥ +5% (шорты выносят). Вход — открытие следующего дня. Стоп 8 / 12%, тейк 2 риска, не дольше 10 дней.
  Фандинг в сделке по архиву (лонг при минусовой ставке ПОЛУЧАЕТ).
Подбор — 2021–2023, проверка — 2024–2026. Депозит: $100, 1/4 депозита ×2 на сделку, не больше 4 сразу, 1 монета — 1 сделка.
"""
import datetime as dt
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
from rotation import daily, EXCL
from spot_listing2 import funding

OUT = "results/long_ideas"
MODE = os.environ.get("MODE", "breakout")


def universe():
    try:
        import tradfi
        tf = set(tradfi.TRADFI)
    except Exception:  # noqa: BLE001
        tf = set()
    return [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in EXCL and s not in tf]


def trade(k, i, entry, stop_pct, rr, days, fund_day=0.03, fund=None):
    """Лонг с дня i по цене entry. Возврат (итог %, дней)."""
    sl, tp = entry * (1 - stop_pct / 100), entry * (1 + stop_pct * rr / 100)
    j_end = min(len(k) - 1, i + days - 1)
    for j in range(i, j_end + 1):
        if k.l[j] <= sl:
            res, n = -stop_pct, j - i + 1; break
        if k.h[j] >= tp:
            res, n = stop_pct * rr, j - i + 1; break
    else:
        res, n = (k.c[j_end] / entry - 1) * 100, j_end - i + 1
    f = fund(k.t[i], k.t[i] + n * 86400_000) if fund else -fund_day * n
    return res - 0.1 + f, n


def compound(T):
    T = T.sort_values("t")
    eq = peak = 100.0; mdd = 0.0; op = []
    for r in T.to_dict("records"):
        for o in sorted([o for o in op if o[0] <= r["t"]]):
            eq += o[1]; op.remove(o); peak = max(peak, eq); mdd = max(mdd, 1 - eq / peak)
        if len(op) >= 4 or r["sym"] in [o[2] for o in op]:
            continue
        op.append((r["t"] + r["n"] * 86400_000, eq * 0.25 * 2 * r["r"] / 100, r["sym"]))
    for o in op:
        eq += o[1]
    return eq, mdd * 100


def report(T, keys, name):
    L = [f"# {name}", "", __doc__.strip(), ""]
    rows = []
    for key, g in T.groupby(keys):
        y = g.groupby("год")["r"].mean()
        e1, d1 = compound(g[g["год"] <= 2023]); e2, d2 = compound(g[g["год"] >= 2024])
        rows.append({**dict(zip(keys, key if isinstance(key, tuple) else (key,))), "сделок": len(g),
                     "средняя 21–23 %": g[g["год"] <= 2023]["r"].mean(), "средняя 24–26 %": g[g["год"] >= 2024]["r"].mean(),
                     "в плюсе %": (g["r"] > 0).mean() * 100, **{str(k): v for k, v in y.items()},
                     "$100 21–23": e1, "просадка 21–23": d1, "$100 24–26": e2, "просадка 24–26": d2})
    R = pd.DataFrame(rows).sort_values("средняя 21–23 %", ascending=False)
    R.to_csv(f"{OUT}/{MODE}_variants.csv", index=False)
    L += ["## Варианты (отсортировано по подбору 2021–23)", "", R.round(2).to_markdown(index=False)]
    open(f"{OUT}/{MODE}_summary.md", "w").write("\n".join(L))
    print("\n".join(L[:30]))


def main():
    os.makedirs(OUT, exist_ok=True)
    syms = universe()
    with ThreadPoolExecutor(16) as ex:
        data = {s: k for s, k in ex.map(daily, syms) if k is not None and len(k) > 60}
    print("монет", len(data), flush=True)
    rows = []
    if MODE == "breakout":
        for s, k in data.items():
            k = k.reset_index(drop=True)
            liq = k.qv.rolling(7, min_periods=5).mean().to_numpy()
            for N in (30, 60, 90):
                hiN = k.h.rolling(N).max().shift(1).to_numpy()
                br = np.nonzero((k.c.to_numpy() > hiN) & (np.arange(len(k)) >= 30) & (liq >= 5e6))[0]
                last = -99
                for i in br:
                    if i - last < 10 or i + 2 >= len(k):
                        last = i if i - last < 10 else last
                        continue
                    last = i; lvl = hiN[i]
                    yr = pd.Timestamp(int(k.t[i + 1]), unit="ms").year
                    for st in (5, 8, 12):
                        for rr in (2, 3):
                            r, n = trade(k, i + 1, k.o[i + 1], st, rr, 20)
                            rows.append({"sym": s, "t": int(k.t[i + 1]), "год": yr, "N": N, "вход": "сразу", "стоп": st, "тейк R": rr, "r": r, "n": n})
                            for j in range(i + 1, min(len(k), i + 8)):          # ретест: касание уровня до 7 дней
                                if k.l[j] <= lvl:
                                    e = min(lvl, k.o[j])
                                    r, n = trade(k, j, e, st, rr, 20)
                                    rows.append({"sym": s, "t": int(k.t[j]), "год": yr, "N": N, "вход": "ретест", "стоп": st, "тейк R": rr, "r": r, "n": n})
                                    break
        T = pd.DataFrame(rows)
        T = T[(T["год"] >= 2021) & (T["год"] <= 2026)]
        T.to_csv(f"{OUT}/breakout_trades.csv.gz", index=False)
        report(T, ["N", "вход", "стоп", "тейк R"], "№2 Пробой максимума (лонг)")
    else:
        cand = []
        for s, k in data.items():
            k = k.reset_index(drop=True)
            liq = k.qv.rolling(7, min_periods=5).mean().to_numpy()
            up = (k.c / k.o - 1).to_numpy() * 100
            for i in np.nonzero((up >= 5) & (liq >= 5e6) & (np.arange(len(k)) >= 30))[0]:
                if i + 2 < len(k) and k.t[i] >= pd.Timestamp("2021-01-01").timestamp() * 1000:
                    cand.append((s, i))
        need = {}
        for s, i in cand:
            need.setdefault(s, []).append(i)
        print("кандидатов (рост ≥5%)", len(cand), flush=True)

        def fsym(s):
            k = data[s].reset_index(drop=True)
            idx = need[s]
            f = funding(s, int(k.t[min(idx)]) - 86400_000, int(k.t[max(idx)]) + 12 * 86400_000)
            return s, f
        with ThreadPoolExecutor(16) as ex:
            FU = dict(ex.map(fsym, list(need)))
        for s, idxs in need.items():
            f = FU.get(s)
            if f is None:
                continue
            k = data[s].reset_index(drop=True)
            ft, fr = f.t.to_numpy(), f.r.to_numpy() * 100
            fsum = lambda a, b: fr[(ft >= a) & (ft < b)].sum()
            last = -99
            for i in idxs:
                if i - last < 5:
                    continue
                day_f = fsum(k.t[i], k.t[i] + 86400_000)
                if day_f > -0.1:
                    continue
                last = i
                yr = pd.Timestamp(int(k.t[i + 1]), unit="ms").year
                for st in (8, 12):
                    r, n = trade(k, i + 1, k.o[i + 1], st, 2, 10, fund=lambda a, b: -fsum(a, b))
                    rows.append({"sym": s, "t": int(k.t[i + 1]), "год": yr, "стоп": st, "фандинг дня": "≤ −0,3%" if day_f <= -0.3 else "−0,1…−0,3%",
                                 "r": r, "n": n})
        T = pd.DataFrame(rows)
        T.to_csv(f"{OUT}/squeeze_trades.csv.gz", index=False)
        report(T, ["стоп", "фандинг дня"], "№4 Сквиз шортистов (лонг)")


if __name__ == "__main__":
    main()
