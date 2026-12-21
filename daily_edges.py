"""Ежедневные мелкие несовершенства (21.12.2026): 1) время суток, 2) ловля «шпилек» лимитками.

1) ВРЕМЯ СУТОК. Часовые свечи фьючерсов 2022-01 – 2026-11: BTC, ETH, «альт-индекс» (медиана 30 крупных альтов) и
   «мелкие» (медиана 20 мелких альтов). Средний ход за каждый час UTC по годам, доля роста. Стратегия «лонг/шорт
   в лучший/худший час» — час выбираем по 2022–2024, проверяем на 2025 и 2026 (комиссия: лимитками ~0,04% за круг).
2) ШПИЛЬКИ. Минутные свечи 2025-01 – 2026-11, 40 альтов (крупные + мелкие из истории шорта). Каждую минуту висит
   лимит на покупку на X% ниже закрытия прошлой минуты. Если минута проколола уровень — куплено по уровню.
   Выход: тейк +Y% от входа, стоп −Z%, или по времени T мин по закрытию. После сделки пауза 60 мин по монете.
   Комиссия: вход мейкер 0,02%, выход тейкер 0,05% (≈0,07% за круг). X = 3/5/8%, Y = 1/2/4%, Z = 5/10%, T = 15/60/240.
MODE=hours | wick (шардами: SHARD/NSHARDS) | wick_combine
"""
import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL

OUT = "results/daily_edges"
os.makedirs(OUT, exist_ok=True)
BIG = ["ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "ADAUSDT", "TRXUSDT", "AVAXUSDT", "LINKUSDT", "DOTUSDT",
       "LTCUSDT", "BCHUSDT", "NEARUSDT", "UNIUSDT", "APTUSDT", "ARBUSDT", "OPUSDT", "SUIUSDT", "FILUSDT", "ATOMUSDT",
       "INJUSDT", "TIAUSDT", "SEIUSDT", "AAVEUSDT", "ETCUSDT", "HBARUSDT", "XLMUSDT", "ICPUSDT", "RENDERUSDT", "WLDUSDT"]
SMALL = ["RAREUSDT", "ARKUSDT", "SPELLUSDT", "GASUSDT", "SKLUSDT", "API3USDT", "SAFEUSDT", "HIVEUSDT", "NMRUSDT",
         "SUPERUSDT", "STEEMUSDT", "UMAUSDT", "ALICEUSDT", "POLYXUSDT", "ACEUSDT", "AXLUSDT", "ONGUSDT", "ONTUSDT",
         "AUCTIONUSDT", "ANKRUSDT", "MAGICUSDT", "XAIUSDT", "IOSTUSDT", "1000XECUSDT"]
WICK = BIG[10:30] + SMALL[:20]


# ------------------------------------------------------------------ 1) часы
def hours():
    d0, d1 = dt.date(2022, 1, 1), dt.date(2026, 11, 30)
    def cl(s):
        k = PL.klines_any("um", s, d0, d1)
        return s, None if k is None else k.set_index("open_time").pipe(lambda x: x.close / x.open - 1)
    with ThreadPoolExecutor(8) as ex:
        R = dict(ex.map(cl, ["BTCUSDT"] + BIG + SMALL))
    R = {k: v for k, v in R.items() if v is not None}
    M = pd.DataFrame(R).sort_index() * 100
    M.index = pd.to_datetime(M.index, unit="ms")
    S = pd.DataFrame({"BTC": M["BTCUSDT"], "ETH": M.get("ETHUSDT"),
                      "альты": M[[c for c in BIG if c in M and c != "ETHUSDT"]].median(axis=1),
                      "мелкие": M[[c for c in SMALL if c in M]].median(axis=1)})
    S["час UTC"], S["год"] = S.index.hour, S.index.year
    L = [__doc__.strip().split("\n2)")[0], ""]
    for col in ("BTC", "ETH", "альты", "мелкие"):
        t = S.pivot_table(index="час UTC", columns="год", values=col, aggfunc="mean").round(3)
        up = S.groupby("час UTC")[col].apply(lambda x: (x > 0).mean() * 100).round(0)
        t["рост % (все годы)"] = up
        t["Киев (зима)"] = [(h + 2) % 24 for h in t.index]
        L += [f"## {col}: средний ход за час, % (по годам)", "", t.to_markdown(), ""]
    # стратегия: по 2022–2024 выбираем лучший и худший час для каждого ряда, проверяем 2025, 2026
    rows = []
    for col in ("BTC", "ETH", "альты", "мелкие"):
        ins = S[S["год"] <= 2024].groupby("час UTC")[col].mean()
        for side, h in (("лонг в лучший час", ins.idxmax()), ("шорт в худший час", ins.idxmin())):
            sg = 1 if side.startswith("лонг") else -1
            r = {"ряд": col, "сделка": side, "час UTC": h, "2022–24 средн %": round(sg * ins[h], 3)}
            for y in (2025, 2026):
                v = sg * S[(S["год"] == y) & (S["час UTC"] == h)][col]
                r[f"{y} средн %"] = round(v.mean(), 3); r[f"{y} за вычетом 0,04%"] = round(v.mean() - 0.04, 3)
                r[f"{y} рост/успех %"] = round((v > 0).mean() * 100)
            rows.append(r)
    L[2:2] = ["## Итог: лучший/худший час по 2022–2024 → проверка на 2025 и 2026", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # блоки по 4 часа (сессии)
    S["блок"] = (S["час UTC"] // 4) * 4
    t = S.pivot_table(index="блок", columns="год", values="альты", aggfunc="sum").div(S.pivot_table(index="блок", columns="год", values="альты", aggfunc="count")).mul(4).round(3)
    L += ["## Альты: средний ход за 4-часовой блок (UTC начала), %", "", t.to_markdown(), ""]
    open(f"{OUT}/hours_summary.md", "w").write("\n".join(L))
    print("\n".join(L[:30]))


# ------------------------------------------------------------------ 2) шпильки
XS, YS, ZS, TS = (3, 5, 8), (1, 2, 4), (5, 10), (15, 60, 240)
FEE = 0.07


def mins_month(sym, m):
    f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/1m/{sym}-1m-{m:%Y-%m}.zip")
    if f is None:
        return None
    f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :5].astype(float)
    f.columns = ["t", "o", "h", "l", "c"]
    return f


def wick_coin(sym):
    parts = [x for x in (mins_month(sym, m) for m in Hst.months(dt.date(2025, 1, 1), dt.date(2026, 11, 30))) if x is not None]
    if not parts:
        return []
    k = pd.concat(parts).drop_duplicates("t").sort_values("t").reset_index(drop=True)
    t, o, h, l, c = (k[x].to_numpy() for x in ("t", "o", "h", "l", "c"))
    n = len(k); out = []
    for X in XS:
        lvl = np.r_[np.nan, c[:-1]] * (1 - X / 100)
        hit = np.nonzero(l <= lvl)[0]
        last = -10**9
        for i in hit:
            if t[i] - last < 60 * 60_000:
                continue
            e = lvl[i]
            # если открытие минуты уже ниже уровня — исполнится по открытию (гэп)
            e = min(e, o[i])
            last = t[i]
            for Y in YS:
                for Z in ZS:
                    for T in TS:
                        end = min(n, i + T)
                        r = None
                        # в минуту входа: после касания могли сразу отскочить — консервативно: стоп проверяем первым
                        for j in range(i, end):
                            if l[j] <= e * (1 - Z / 100):
                                r = -Z; break
                            if h[j] >= e * (1 + Y / 100) and j > i:
                                r = Y; break
                        if r is None:
                            r = (c[end - 1] / e - 1) * 100
                        out.append((sym, int(t[i]), X, Y, Z, T, r - FEE))
    return out


def wick():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    mine = WICK[k_::n_]
    R = []
    for s in mine:
        try:
            r = wick_coin(s); R += r
            print(s, len(r), flush=True)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R, columns=["symbol", "t", "X", "Y", "Z", "T", "r"]).to_csv(f"{OUT}/parts/w{k_}.csv.gz", index=False)


def wick_combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/w*.csv.gz"))
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year
    A["мелкая"] = A.symbol.isin(SMALL)
    g = A.groupby(["X", "Y", "Z", "T"])
    T = pd.DataFrame({"сделок": g.size(), "в день": (g.size() / 700).round(1), "средняя %": g.r.mean().round(3),
                      "в плюсе %": g.r.apply(lambda x: (x > 0).mean() * 100).round(0),
                      "2025": A[A["год"] == 2025].groupby(["X", "Y", "Z", "T"]).r.mean().round(3),
                      "2026": A[A["год"] == 2026].groupby(["X", "Y", "Z", "T"]).r.mean().round(3),
                      "крупные": A[~A["мелкая"]].groupby(["X", "Y", "Z", "T"]).r.mean().round(3),
                      "мелкие": A[A["мелкая"]].groupby(["X", "Y", "Z", "T"]).r.mean().round(3),
                      "сумма %": g.r.sum().round(0)}).sort_values("средняя %", ascending=False)
    L = ["# 2) Ловля шпилек лимитками", "", __doc__.strip().split("2) ШПИЛЬКИ.")[1].split("MODE=")[0].strip(), "",
         f"Монет: {A.symbol.nunique()}. Комиссия {FEE}% за круг уже вычтена.", "", T.reset_index().to_markdown(index=False)]
    best = T.index[0]
    b = A[(A.X == best[0]) & (A.Y == best[1]) & (A.Z == best[2]) & (A["T"] == best[3])]
    L += ["", f"Лучший вариант {best}: по монетам (топ и худшие):", "",
          b.groupby("symbol").r.agg(["size", "mean", "sum"]).round(2).sort_values("sum").to_markdown()]
    open(f"{OUT}/wick_summary.md", "w").write("\n".join(L))
    print("\n".join(L[:40]))


if __name__ == "__main__":
    {"hours": hours, "wick": wick, "wick_combine": wick_combine}[os.environ.get("MODE", "hours")]()
