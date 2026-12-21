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
import re
import time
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


# 2б) строгая проверка: модели исполнения
FILLS = {"лимит, цена ушла на 0,1% ниже": ("lim", 0.1), "лимит, цена ушла на 0,3% ниже": ("lim", 0.3),
         "условный по рынку, проскальзывание 0,2%": ("cond", 0.2), "условный по рынку, проскальзывание 0,5%": ("cond", 0.5)}
YS2, ZS2, TS2 = (2, 4), (5, 10), (15, 60, 240)


def wick2_coin(sym):
    d0 = dt.date.fromisoformat(os.environ.get("WSTART", "2025-01-01"))
    parts = [x for x in (mins_month(sym, m) for m in Hst.months(d0, dt.date(2026, 11, 30))) if x is not None]
    if not parts:
        return []
    k = pd.concat(parts).drop_duplicates("t").sort_values("t").reset_index(drop=True)
    t, o, h, l, c = (k[x].to_numpy() for x in ("t", "o", "h", "l", "c"))
    n = len(k); out = []
    for X in [int(x) for x in os.environ.get("WX", "3,5,8").split(",")]:
        lvl = np.r_[np.nan, c[:-1]] * (1 - X / 100)
        for fname, (kind, par) in FILLS.items():
            if kind == "lim":
                hit = np.nonzero(l <= lvl * (1 - par / 100))[0]
            else:
                hit = np.nonzero(l <= lvl)[0]
            last = -10**12
            for i in hit:
                if t[i] - last < 60 * 60_000:
                    continue
                last = t[i]
                base = min(lvl[i], o[i])                         # гэп: открытие минуты уже ниже уровня
                if kind == "lim":
                    e, fee = base, 0.02 + 0.05
                else:
                    e, fee = base * (1 + par / 100), 0.05 + 0.05
                end = min(n, i + max(TS2) + 1)
                hh, ll, cc = h[i:end], l[i:end], c[i:end]
                for Z in ZS2:
                    st = np.nonzero(ll <= e * (1 - Z / 100))[0]
                    for Y in YS2:
                        tk = np.nonzero(hh[1:] >= e * (1 + Y / 100))[0] + 1      # тейк — не в минуту входа
                        for T in TS2:
                            s_ = st[st < T]; t_ = tk[tk < T]
                            a = s_[0] if len(s_) else 10**9; b = t_[0] if len(t_) else 10**9
                            if a <= b and a < 10**9:
                                r, j = -Z, a
                            elif b < 10**9:
                                r, j = Y, b
                            else:
                                j = min(T, len(cc)) - 1; r = (cc[j] / e - 1) * 100
                            out.append((sym, int(t[i]), int(t[i] + (j + 1) * 60_000), X, fname, Y, Z, T, r - fee))
    return out


# 2в) признаки для отбора (X = 5%, тейк 4%, стоп 10%, 60 мин; исполнение — лимит −0,1% и условный +0,2%)
def mins_month_v(sym, m):
    f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/1m/{sym}-1m-{m:%Y-%m}.zip")
    if f is None:
        return None
    f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4, 7]].astype(float)
    f.columns = ["t", "o", "h", "l", "c", "qv"]
    return f


_BTC = {}
W3START = dt.date.fromisoformat(os.environ.get("W3START", "2021-01-01"))
W3TAG = os.environ.get("W3TAG", "")


def w3_syms():
    f = os.environ.get("W3SYMS")
    return open(f).read().split() if f else WICK


def w3_prep():
    """Все USDT-перпы Binance, у которых капа по CoinGecko сейчас ≥ $20M."""
    caps = Hst.coingecko_mcaps(pages=8)
    out = [x for x in Hst.list_symbols() if caps.get(Hst.base_asset(x), 0) >= 20e6 and x not in ("BTCUSDT", "ETHUSDT", "USDCUSDT")]
    perps = out
    os.makedirs(OUT, exist_ok=True)
    open(f"{OUT}/w3_syms.txt", "w").write("\n".join(sorted(out)))
    print(len(perps), "перпов,", len(out), "с капой ≥ $20M")


def btc_1m():
    if "k" not in _BTC:
        parts = [x for x in (mins_month_v("BTCUSDT", m) for m in Hst.months(W3START, dt.date(2026, 11, 30))) if x is not None]
        k = pd.concat(parts).drop_duplicates("t").sort_values("t").reset_index(drop=True)
        _BTC["k"] = (k.t.to_numpy(), k.o.to_numpy(), k.l.to_numpy(), k.c.to_numpy())
    return _BTC["k"]


def wick3_coin(sym):
    parts = [x for x in (mins_month_v(sym, m) for m in Hst.months(W3START, dt.date(2026, 11, 30))) if x is not None]
    if not parts:
        return []
    k = pd.concat(parts).drop_duplicates("t").sort_values("t").reset_index(drop=True)
    t, o, h, l, c, qv = (k[x].to_numpy() for x in ("t", "o", "h", "l", "c", "qv"))
    bt, bo, bl, bc = btc_1m()
    n = len(k); out = []
    X, Y, Z, T = 5, 4, 10, 60
    lvl = np.r_[np.nan, c[:-1]] * (1 - X / 100)
    hit = np.nonzero(l <= lvl)[0]
    vol60 = pd.Series(qv).rolling(60, min_periods=30).mean().shift(1).to_numpy()
    turn24 = pd.Series(qv).rolling(1440, min_periods=600).sum().shift(1).to_numpy()
    last = -10**12
    for i in hit:
        if t[i] - last < 3600_000 or i < 1440:
            continue
        last = t[i]
        base = min(lvl[i], o[i])
        j = int(np.searchsorted(bt, t[i]))
        btc_min = (bl[j] / bo[j] - 1) * 100 if j < len(bt) and bt[j] == t[i] else np.nan
        btc_1h = (bo[j] / bc[max(0, j - 60)] - 1) * 100 if j < len(bt) and j >= 60 else np.nan
        row = {"symbol": sym, "t": int(t[i]), "глубина %": (l[i] / lvl[i] - 1) * 100,
               "монета 1ч до %": (c[i - 1] / c[max(0, i - 61)] - 1) * 100, "монета 24ч до %": (c[i - 1] / c[i - 1441] - 1) * 100,
               "объём минуты x": qv[i] / vol60[i] if vol60[i] > 0 else np.nan, "оборот 24ч $M": turn24[i] / 1e6,
               "BTC минута min %": btc_min, "BTC 1ч до %": btc_1h, "час UTC": pd.Timestamp(int(t[i]), unit="ms").hour}
        for fname, (e, fee, ok) in {"лимит": (base, 0.07, l[i] <= lvl[i] * 0.999), "условный": (base * 1.002, 0.1, True)}.items():
            if not ok:
                row[f"r {fname}"] = np.nan; continue
            end = min(n, i + T)
            hh, ll, cc = h[i:end], l[i:end], c[i:end]
            st = np.nonzero(ll <= e * (1 - Z / 100))[0]; tk = np.nonzero(hh[1:] >= e * (1 + Y / 100))[0] + 1
            a = st[0] if len(st) else 10**9; b = tk[0] if len(tk) else 10**9
            r = -Z if (a <= b and a < 10**9) else (Y if b < 10**9 else (cc[-1] / e - 1) * 100)
            row[f"r {fname}"] = r - fee
        out.append(row)
    return out


def pump3_coin(sym):
    """Зеркало шпилек: свеча проколола вверх +X% от закрытия прошлой минуты → условный ордер на продажу (шорт)."""
    parts = [x for x in (mins_month_v(sym, m) for m in Hst.months(W3START, dt.date(2026, 11, 30))) if x is not None]
    if not parts:
        return []
    k = pd.concat(parts).drop_duplicates("t").sort_values("t").reset_index(drop=True)
    t, o, h, l, c, qv = (k[x].to_numpy() for x in ("t", "o", "h", "l", "c", "qv"))
    bt, bo, bl, bc = btc_1m()
    n = len(k); out = []
    vol60 = pd.Series(qv).rolling(60, min_periods=30).mean().shift(1).to_numpy()
    turn24 = pd.Series(qv).rolling(1440, min_periods=600).sum().shift(1).to_numpy()
    prev = np.r_[np.nan, c[:-1]]
    for X in (5, 10):
        lvl = prev * (1 + X / 100)
        hit = np.nonzero(h >= lvl)[0]
        last = -10**12
        for i in hit:
            if t[i] - last < 3600_000 or i < 1440:
                continue
            last = t[i]
            base = max(lvl[i], o[i])
            j = int(np.searchsorted(bt, t[i]))
            btc_max = (bc[j] / bo[j] - 1) * 100 if j < len(bt) and bt[j] == t[i] else np.nan
            row = {"symbol": sym, "t": int(t[i]), "X": X, "выше уровня %": (h[i] / lvl[i] - 1) * 100,
                   "монета 24ч до %": (c[i - 1] / c[i - 1441] - 1) * 100,
                   "объём минуты x": qv[i] / vol60[i] if vol60[i] > 0 else np.nan, "оборот 24ч $M": turn24[i] / 1e6,
                   "BTC минута %": btc_max}
            for fname, (e, fee, ok) in {"лимит": (base, 0.07, h[i] >= lvl[i] * 1.001), "условный": (base * 0.998, 0.1, True)}.items():
                for Y, Z, T in ((4, 10, 60), (4, 10, 240), (10, 20, 240), (10, 20, 1440)):
                    key = f"r {fname} t{Y}/s{Z}/{T}м"
                    if not ok:
                        row[key] = np.nan; continue
                    end = min(n, i + T)
                    hh, ll, cc = h[i:end], l[i:end], c[i:end]
                    st = np.nonzero(hh[1:] >= e * (1 + Z / 100))[0] + 1
                    tk = np.nonzero(ll[1:] <= e * (1 - Y / 100))[0] + 1
                    a = st[0] if len(st) else 10**9; b = tk[0] if len(tk) else 10**9
                    r = -Z if (a <= b and a < 10**9) else (Y if b < 10**9 else -(cc[-1] / e - 1) * 100)
                    row[key] = r - fee
            out.append(row)
    return out


def pump3():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    R = []
    for s in w3_syms()[k_::n_]:
        try:
            r = pump3_coin(s); R += r; print(s, len(r), flush=True)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
    os.makedirs(f"{OUT}/parts3", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts3/w{k_}.csv.gz", index=False)


def pump3_combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts3/w*.csv.gz"))
    A.to_csv(f"{OUT}/pump3{W3TAG}_all.csv.gz", index=False)
    print(len(A))


def wick3():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    R = []
    for s in w3_syms()[k_::n_]:
        try:
            r = wick3_coin(s); R += r; print(s, len(r), flush=True)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
    os.makedirs(f"{OUT}/parts3", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts3/w{k_}.csv.gz", index=False)


def wick3_combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts3/w*.csv.gz")).sort_values("t").reset_index(drop=True)
    tm = A.t.to_numpy()
    A["шпилек рядом (±5 мин)"] = [int(((tm >= x - 300_000) & (tm <= x + 300_000)).sum() - 1) for x in tm]
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year
    A["выборка"] = np.where(A["год"] <= 2023, "подбор 2021–23", "проверка 2024–26")
    feats = ["глубина %", "монета 1ч до %", "монета 24ч до %", "объём минуты x", "оборот 24ч $M", "BTC минута min %",
             "BTC 1ч до %", "шпилек рядом (±5 мин)", "час UTC"]
    L = ["# 2в) Шпильки: условия отбора монет/моментов", "",
         "Ордер −5% от закрытия прошлой минуты, тейк +4%, стоп −10%, 60 мин. «лимит» — исполнен, если цена ушла ниже ещё на 0,1%;",
         "«условный» — по уровню +0,2% проскальзывания, комиссия 0,1%. Группы (терции) задаём по 2021–2023, проверяем на 2024–2026.",
         "Признаки — только то, что известно в момент исполнения (шпилек рядом — включая 5 мин после: для живого бота это не",
         "годится напрямую, смотреть как подсказку).", "",
         "Без отбора: " + "; ".join(f"{s_}: {len(g)} сделок, лимит {g['r лимит'].mean():+.2f}%, условный {g['r условный'].mean():+.2f}%"
                                    for s_, g in A.groupby("выборка")), ""]
    verdict = []
    for f in feats:
        tr = A[A["выборка"] == "подбор 2021–23"][f].dropna()
        if f == "шпилек рядом (±5 мин)":
            grp = A[f].map(lambda v: "0" if v == 0 else ("1–2" if v <= 2 else "3+"))
        elif f == "час UTC":
            grp = A[f].map(lambda v: f"{(v // 6) * 6:02d}–{(v // 6) * 6 + 5:02d}")
        else:
            q1, q2 = tr.quantile([1 / 3, 2 / 3])
            grp = A[f].map(lambda v: "нет" if pd.isna(v) else (f"≤ {q1:.3g}" if v <= q1 else (f"> {q2:.3g}" if v > q2 else f"{q1:.3g}…{q2:.3g}")))
        A["_g"] = grp
        t = A.pivot_table(index="_g", columns="выборка", values=["r лимит", "r условный"], aggfunc="mean").round(2)
        t.columns = [f"{a_} · {b_}" for a_, b_ in t.columns]
        t["n проверка"] = A[A["выборка"] == "проверка 2024–26"].groupby("_g").size()
        L += [f"## {f}", "", t.to_markdown(), ""]
        g_tr = A[A["выборка"] == "подбор 2021–23"].groupby("_g")["r условный"].agg(["mean", "size"])
        g_tr = g_tr[g_tr["size"] >= 30]
        if len(g_tr) >= 2:
            best = g_tr["mean"].idxmax()
            te = A[A["выборка"] == "проверка 2024–26"]
            verdict.append({"признак": f, "лучшая группа (по 2021–23)": best, "подбор: было → стало": f"{A[A['выборка'] == 'подбор 2021–23']['r условный'].mean():+.2f} → {g_tr.loc[best, 'mean']:+.2f}",
                            "проверка: было → стало": f"{te['r условный'].mean():+.2f} → {te[te['_g'] == best]['r условный'].mean():+.2f}",
                            "сделок в проверке": int((te["_g"] == best).sum()),
                            "по годам 2024/25/26": " / ".join(f"{te[(te['_g'] == best) & (te['год'] == y)]['r условный'].mean():+.2f}" for y in (2024, 2025, 2026))})
    L[8:8] = ["## Итог: оставить только лучшую группу (выбрана по 2021–23, условный ордер)", "", pd.DataFrame(verdict).to_markdown(index=False), ""]
    A.drop(columns="_g").to_csv(f"{OUT}/wick3{W3TAG}_all.csv.gz", index=False)
    open(f"{OUT}/wick3{W3TAG}_summary.md", "w").write("\n".join(L))
    print("\n".join(L[:30]))


def wick2():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    R = []
    for s in w3_syms()[k_::n_]:
        try:
            r = wick2_coin(s); R += r; print(s, len(r), flush=True)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
    os.makedirs(f"{OUT}/parts2", exist_ok=True)
    pd.DataFrame(R, columns=["symbol", "t", "t_out", "X", "исполнение", "Y", "Z", "T", "r"]).to_csv(f"{OUT}/parts2/w{k_}.csv.gz", index=False)


def compound(df, k=0.125, lev=2, maxpos=4):
    """$100, на сделку k депозита × плечо, не больше maxpos одновременно, по времени входа."""
    df = df.sort_values("t")
    eq, peak, mdd, op = 100.0, 100.0, 0.0, []
    for r in df.itertuples(index=False):
        for o_ in sorted([x for x in op if x[0] <= r.t]):
            eq += o_[1]; op.remove(o_); peak = max(peak, eq); mdd = max(mdd, 1 - eq / peak)
        if len(op) >= maxpos or eq <= 10:
            continue
        op.append((r.t_out, eq * k * lev * r.r / 100))
    for o_ in op:
        eq += o_[1]
    peak = max(peak, eq); mdd = max(mdd, 1 - eq / peak)
    return eq, mdd * 100


def wick2_combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts2/w*.csv.gz"))
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year
    A["мес"] = pd.to_datetime(A.t, unit="ms").dt.strftime("%Y-%m")
    keys = ["исполнение", "X", "Y", "Z", "T"]
    rows = []
    for key, g in A.groupby(keys):
        m = g.groupby("мес").r.sum()
        streak = cur = 0
        for v in g.sort_values("t").r:
            cur = cur + 1 if v < 0 else 0; streak = max(streak, cur)
        eq, dd = compound(g)
        rows.append({**dict(zip(keys, key)), "сделок": len(g), "в день": round(len(g) / max(1, (g.t.max() - g.t.min()) / 86_400_000), 1),
                     "средняя %": round(g.r.mean(), 3), "в плюсе %": round((g.r > 0).mean() * 100),
                     **{str(y): f"{g[g['год'] == y].r.mean():+.2f} ({(g['год'] == y).sum()})" for y in sorted(A["год"].unique())},
                     "мес в плюсе": f"{(m > 0).sum()}/{len(m)}", "худший мес %": round(m.min(), 1),
                     "убытков подряд": streak, "$100 → (1/8 ×2, ≤4)": round(eq), "просадка %": round(dd)})
    T = pd.DataFrame(rows).sort_values("средняя %", ascending=False)
    L = ["# 2б) Шпильки: строгая проверка исполнения", "",
         "Лимит: исполнен, только если цена ушла НИЖЕ уровня ещё на 0,1 / 0,3% (очередь); комиссия 0,02% + 0,05%.",
         "Условный (TAKE_PROFIT_MARKET на покупку, маржа не резервируется): срабатывает при касании, исполнение по рынку",
         "хуже уровня на 0,2 / 0,5%; комиссия 0,05% + 0,05%. Стоп проверяется и в минуту входа, тейк — со следующей минуты.",
         "После сделки пауза 60 мин по монете. 40 монет, 2025-01 – 2026-11. Сложный процент: 1/8 депозита ×2, до 4 сделок сразу.", ""]
    for f in FILLS:
        L += [f"## {f}", "", T[T["исполнение"] == f].drop(columns="исполнение").head(12).to_markdown(index=False), ""]
    T.to_csv(f"{OUT}/wick2_table.csv", index=False)
    open(f"{OUT}/wick2_summary.md", "w").write("\n".join(L))
    print("\n".join(L[:30]))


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
    {"hours": hours, "wick": wick, "wick_combine": wick_combine, "wick2": wick2, "wick2_combine": wick2_combine, "wick3": wick3, "pump3": pump3, "pump3_combine": pump3_combine, "w3_prep": w3_prep, "wick3_combine": wick3_combine}[os.environ.get("MODE", "hours")]()
