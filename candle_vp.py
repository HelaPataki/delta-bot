"""Профиль объёма дневной свечи + MA50 (идея Анастасии 15.12.2026).

ПРАВИЛО: берём дневную свечу (UTC). Строим её профиль объёма по 15-минутным свечам внутри дня: объём каждой
  15-минутки равномерно раскладываем по её диапазону, 40 уровней на диапазон дня. POC — уровень с наибольшим объёмом,
  зона стоимости (VAH–VAL) — 70% объёма вокруг POC.
СИГНАЛ: POC, VAH и VAL все лежат на тени, не на теле: вся зона стоимости выше тела (на верхней тени) или ниже тела
  (на нижней тени). Свеча (закрытие) ниже MA50 → ШОРТ, выше → ЛОНГ. MA50 считаем двумя способами: простая (SMA50)
  и взвешенная по объёму (VWMA50), по дневным закрытиям.
ВХОД по открытию следующего дня. Ход через 1 / 3 / 7 дней. Сделки: стоп 5/10/15 × тейк 5/10/20, до 7 дней,
  стоп раньше тейка в одной свече, комиссия 0,1%, фандинг не учтён.
ВСЕЛЕННАЯ: все USDT-перпетуалы Binance (с делистнутыми, без акций/сырья), с 2022 года, оборот дня ≥ $5M,
  монете ≥ 60 дней. Подбор не делаем — смотрим по годам, нет ли стабильного плюса.
MODE=shard (SHARD/NSHARDS) → MODE=combine.
"""
import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-10-01"
import history as Hst  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/candle_vp"
FROM = pd.Timestamp("2022-01-01").value // 10**6
BINS, VA, MIN_TURN, MIN_AGE, HMAX = 40, 0.70, 5_000_000, 60, 7
STOPS, TAKES, FEE = (5, 10, 15), (5, 10, 20), 0.1
DAY = 86_400_000


def profile(k):
    """k — 15m свечи одного дня (np arrays h,l,v). Возврат POC, VAH, VAL."""
    h, l, v = k
    lo, hi = l.min(), h.max()
    if hi <= lo:
        return None
    edges = np.linspace(lo, hi, BINS + 1)
    vol = np.zeros(BINS)
    for hh, ll, vv in zip(h, l, v):
        a = max(0, min(BINS - 1, int((ll - lo) / (hi - lo) * BINS)))
        b = max(0, min(BINS - 1, int((hh - lo) / (hi - lo) * BINS)))
        vol[a:b + 1] += vv / (b - a + 1)
    if vol.sum() <= 0:
        return None
    p = int(vol.argmax())
    lo_i, hi_i, acc, tot = p, p, vol[p], vol.sum()
    while acc < VA * tot and (lo_i > 0 or hi_i < BINS - 1):
        dn = vol[lo_i - 1] if lo_i > 0 else -1
        up = vol[hi_i + 1] if hi_i < BINS - 1 else -1
        if up >= dn:
            hi_i += 1; acc += vol[hi_i]
        else:
            lo_i -= 1; acc += vol[lo_i]
    mid = (edges[:-1] + edges[1:]) / 2
    return mid[p], edges[hi_i + 1], edges[lo_i]


def trade(e, hi, lo, cl, side, stop, take):
    for i in range(len(hi)):
        if side > 0:
            if lo[i] <= e * (1 - stop / 100):
                return -stop - FEE
            if hi[i] >= e * (1 + take / 100):
                return take - FEE
        else:
            if hi[i] >= e * (1 + stop / 100):
                return -stop - FEE
            if lo[i] <= e * (1 - take / 100):
                return take - FEE
    return side * (cl[-1] / e - 1) * 100 - FEE


def analyse(sym, m15):
    m15 = m15.copy()
    m15["day"] = m15.open_time // DAY * DAY
    g = m15.groupby("day")
    d = pd.DataFrame({"o": g.open.first(), "h": g.high.max(), "l": g.low.min(), "c": g.close.last(),
                      "v": g.volume.sum(), "qv": g.quote_volume.sum(), "n": g.size()}).reset_index()
    d = d[d.n >= 90].reset_index(drop=True)                    # неполные дни — мимо
    d["sma"] = d.c.rolling(50).mean()
    d["vwma"] = (d.c * d.v).rolling(50).sum() / d.v.rolling(50).sum()
    parts = {day: (x.high.values, x.low.values, x.volume.values) for day, x in g if day >= FROM}
    rows = []
    for i in range(MIN_AGE, len(d) - 1):
        r0 = d.iloc[i]
        if r0.day < FROM or r0.qv < MIN_TURN or r0.day not in parts:
            continue
        pr = profile(parts[r0.day])
        if pr is None:
            continue
        poc, vah, val = pr
        btop, bbot = max(r0.o, r0.c), min(r0.o, r0.c)
        where = "верх" if val > btop else ("низ" if vah < bbot else None)
        if where is None:
            continue
        e = d.o.iloc[i + 1]
        nxt = d.iloc[i + 1:i + 1 + HMAX]
        hi, lo, cl = nxt.h.values, nxt.l.values, nxt.c.values
        r = {"symbol": sym, "t": int(r0.day), "год": pd.to_datetime(r0.day, unit="ms").year, "тень": where,
             "зелёная": int(r0.c > r0.o), "тело %": round(abs(r0.c - r0.o) / (r0.h - r0.l) * 100, 1),
             "свеча %": round((r0.h / r0.l - 1) * 100, 2), "оборот $": round(r0.qv),
             "к SMA50 %": round((r0.c / r0.sma - 1) * 100, 2), "к VWMA50 %": round((r0.c / r0.vwma - 1) * 100, 2)}
        for name, n in (("1д", 1), ("3д", 3), ("7д", 7)):
            r[f"ход {name} %"] = round((d.c.iloc[i + n] / e - 1) * 100, 2) if i + n < len(d) else np.nan
        full = len(hi) == HMAX
        for s in STOPS:
            for tk in TAKES:
                r[f"шорт с{s} т{tk}"] = round(trade(e, hi, lo, cl, -1, s, tk), 2) if full else np.nan
                r[f"лонг с{s} т{tk}"] = round(trade(e, hi, lo, cl, 1, s, tk), 2) if full else np.nan
        rows.append(r)
    return rows


def shard():
    k, n = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(("BTCDOM", "USDC"))][k::n]
    rows = []
    for m, s in enumerate(syms):
        try:
            df = Hst.load_klines(s, "15m")
            if df is not None and len(df) > 96 * (MIN_AGE + 10):
                rows += analyse(s, df.reset_index(drop=True))
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if m % 10 == 0:
            print(f"{m}/{len(syms)} {s}: сигналов {len(rows)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k}.csv.gz", index=False)


def combine():
    d = pd.concat([pd.read_csv(f) for f in glob.glob(f"{DIR}/parts/*.csv.gz")], ignore_index=True)
    d.to_csv(f"{DIR}/candle_vp_all.csv.gz", index=False)
    md = [__doc__, f"\nСигналов: {len(d)} (монет {d.symbol.nunique()}); по годам: {d.groupby('год').size().to_dict()}\n",
          "Ячейки: среднее % (доля в плюсе, сделок). Для шорта плюс = цена упала.\n"]
    for ma in ("SMA50", "VWMA50"):
        col = f"к {ma} %"
        for where in ("все", "верх", "низ"):
            g0 = d if where == "все" else d[d["тень"] == where]
            md.append(f"\n## {ma}, зона стоимости на тени: {where}\n")
            for side, mask in (("шорт", g0[col] < 0), ("лонг", g0[col] > 0)):
                g = g0[mask]
                sg = -1 if side == "шорт" else 1
                rows = []
                for p, gp in list(g.groupby("год")) + [("все", g)]:
                    rr = {"сторона": side, "год": p, "сигналов": len(gp)}
                    for nm in ("1д", "3д", "7д"):
                        x = sg * gp[f"ход {nm} %"].dropna()
                        rr[nm] = f"{x.mean():+.2f} ({(x > 0).mean():.0%})" if len(x) else "—"
                    for s, tk in ((5, 5), (5, 10), (10, 10), (10, 20), (15, 20)):
                        x = gp[f"{side} с{s} т{tk}"].dropna()
                        rr[f"с{s}/т{tk}"] = f"{x.mean():+.2f} ({(x > 0).mean():.0%})" if len(x) else "—"
                    rows.append(rr)
                md.append(pd.DataFrame(rows).to_markdown(index=False))
    open(f"{DIR}/candle_vp_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:6000])


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
