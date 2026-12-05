"""
Supertrend 4h (направление) + 15m (точка входа). Идея Анастасии 05.12.2026. 2025 и 2026 год (2025 — проверка).

Оба Supertrend как в TradingView: ATR 10 (RMA) × 3, по закрытию свечи.
НАПРАВЛЕНИЕ: цвет Supertrend на последней ЗАКРЫТОЙ 4h-свече (4h собираем из 15m, границы UTC как на Binance).
ВХОД: 15m-Supertrend меняет цвет В ТУ ЖЕ сторону, что 4h (4h красный → ждём, пока 15m станет красным → шорт;
  4h зелёный → ждём зелёный на 15m → лонг). Вход по закрытию этой 15m-свечи. Если 4h сменил цвет, а 15m уже
  того же цвета — ждём следующей смены 15m в эту сторону (вход не догоняем).
ВЫХОДЫ (комиссия 0,1% на круг; стоп и тейк в одной свече — стоп):
  а) тейк 1,5 / 3 / 4%, стоп 1 / 1,5 / 2 / 3%, до 48 ч, потом по рынку;
  б) без тейка: стоп 1 / 2 / 3% или обратная смена цвета 15m (до 7 дней);
  в) без тейка: стоп 1 / 2 / 3% или смена цвета 4h (по закрытию 4h-свечи, до 14 дней).
Группы по обороту монеты за 24 ч. Депозит: $100, 4 общих слота (как у ботов) и 2 слота, x2, сложный процент.
MODE=shard (SHARD/NSHARDS) → MODE=combine. Живых ботов не трогает.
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
import supertrend as ST
import tradfi

OUT = "results/st_mtf"
D0 = dt.date(2024, 12, 1)
T0 = pd.Timestamp("2025-01-01").value // 10**6
M15, H4 = 15 * 60 * 1000, 4 * 3600 * 1000
TAKES, STOPS = (1.5, 3, 4), (1, 1.5, 2, 3)
FLIP_STOPS = (1, 2, 3)
HOLD, HOLD15, HOLD4 = 48 * 4, 7 * 96, 14 * 96
FEE = 0.1
BUCKETS = [(0, 10e6, "< $10M"), (10e6, 50e6, "$10–50M"), (50e6, 200e6, "$50–200M"), (200e6, 1e15, "≥ $200M")]


def k15(sym):
    today = dt.datetime.now(dt.timezone.utc).date()
    this_month = dt.date(today.year, today.month, 1)
    parts = []
    for m in Hst.months(D0, today):
        if m >= this_month:
            break
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/15m/{sym}-15m-{m:%Y-%m}.zip")
        if f is not None:
            parts.append(f)
    if not parts:
        return None
    df = pd.concat(parts)
    df = df[pd.to_numeric(df.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
    df.columns = Hst.COLS
    return df.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def fixed(h, l, c, i, side, take, stop):
    e = c[i]
    sp, tp = e * (1 - side * stop / 100), e * (1 + side * take / 100)
    end = min(len(c) - 1, i + HOLD)
    for k in range(i + 1, end + 1):
        if (l[k] <= sp) if side > 0 else (h[k] >= sp):
            return -stop - FEE, k
        if (h[k] >= tp) if side > 0 else (l[k] <= tp):
            return take - FEE, k
    return side * (c[end] / e - 1) * 100 - FEE, end


def until(h, l, c, i, side, stop, exit_mask, hold):
    """Стоп или первая свеча, где exit_mask истинна (выход по close этой свечи)."""
    e = c[i]
    sp = e * (1 - side * stop / 100)
    end = min(len(c) - 1, i + hold)
    for k in range(i + 1, end + 1):
        if (l[k] <= sp) if side > 0 else (h[k] >= sp):
            return -stop - FEE, k
        if exit_mask[k]:
            return side * (c[k] / e - 1) * 100 - FEE, k
    return side * (c[end] / e - 1) * 100 - FEE, end


def coin(sym):
    k = k15(sym)
    if k is None or len(k) < 2000:
        return []
    t = k.open_time.to_numpy().astype("int64")
    h, l, c = (k[x].to_numpy(float) for x in ("high", "low", "close"))
    turn = pd.Series(k["quote_volume"].to_numpy(float)).rolling(96, min_periods=96).sum().to_numpy()
    d15 = ST.supertrend(h, l, c)
    g = (t // H4) * H4
    a = k.groupby(g).agg(high=("high", "max"), low=("low", "min"), close=("close", "last"), n=("close", "size"))
    a = a[a.n >= 12]
    d4 = ST.supertrend(a.high.to_numpy(float), a.low.to_numpy(float), a.close.to_numpy(float))
    close4 = a.index.to_numpy().astype("int64") + H4
    # цвет 4h, известный на момент закрытия каждой 15m-свечи
    j = np.searchsorted(close4, t + M15, side="right") - 1
    dir4 = np.where(j >= 0, d4[np.clip(j, 0, None)], 0)
    rows = []
    for i in range(12, len(c) - 1):
        if t[i] < T0 or d15[i] == 0 or d15[i - 1] == 0 or d15[i] == d15[i - 1]:
            continue
        side = int(d15[i])
        if dir4[i] != side:
            continue
        r = {"symbol": sym, "t": int(t[i]) + M15, "сторона": side, "оборот 24ч $": turn[i]}
        for tk in TAKES:
            for st in STOPS:
                p, kk = fixed(h, l, c, i, side, tk, st)
                r[f"т{tk}/с{st}"], r[f"т{tk}/с{st} выход"] = p, int(t[kk]) + M15
        for st in FLIP_STOPS:
            p, kk = until(h, l, c, i, side, st, d15 == -side, HOLD15)
            r[f"разворот15m/с{st}"], r[f"разворот15m/с{st} выход"] = p, int(t[kk]) + M15
            p, kk = until(h, l, c, i, side, st, dir4 == -side, HOLD4)
            r[f"разворот4h/с{st}"], r[f"разворот4h/с{st} выход"] = p, int(t[kk]) + M15
        rows.append(r)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(ST.STABLE)][k_::n_]
    R = []

    def work(s):
        try:
            return coin(s)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(4) as ex:
        for n, r in enumerate(ex.map(work, syms)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(syms)}: сигналов {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def bucket(v):
    for lo, hi, name in BUCKETS:
        if lo <= v < hi:
            return name
    return "нет данных"


def deposit(x, col, slots, start):
    x = x.dropna(subset=[col]).sort_values(["t", "оборот 24ч $"], ascending=[True, False])
    if x.empty:
        return {"сделок": 0}
    eq, open_, busy, taken, peak, mdd, curve = 100.0, [], set(), 0, 100.0, 0.0, []

    def close_upto(tt):
        nonlocal eq, peak, mdd
        for o in sorted([o for o in open_ if o[0] <= tt]):
            eq += o[3] * 2 * o[2] / 100
            busy.discard(o[1])
            open_.remove(o)
            peak = max(peak, eq)
            mdd = max(mdd, (1 - eq / peak) * 100)
            curve.append((o[0], eq))

    for tt, sym, pnl, ex in zip(x["t"], x["symbol"], x[col], x[col + " выход"]):
        close_upto(tt)
        if len(open_) >= slots or sym in busy or eq <= 1:
            continue
        open_.append((ex, sym, pnl, eq / slots))
        busy.add(sym)
        taken += 1
    close_upto(10**15)
    cv = pd.DataFrame(curve, columns=["t", "eq"])
    cv["m"] = pd.to_datetime(cv.t, unit="ms").dt.to_period("M")
    me = cv.groupby("m").eq.last()
    me = me.reindex(pd.period_range(pd.Timestamp(start).to_period("M"), me.index.max(), freq="M")).ffill().fillna(100)
    mret = me.pct_change().fillna(me.iloc[0] / 100 - 1) * 100
    days = max(1, (cv.t.max() - pd.Timestamp(start).value // 10**6) / (24 * 3600 * 1000))
    return {"сделок": taken, "$100 → $": round(eq, 1), "≈ % в день": round(((eq / 100) ** (1 / days) - 1) * 100, 2),
            "макс. просадка %": round(mdd, 1), "месяцев в плюсе": f"{(mret > 0).sum()} из {len(mret)}"}


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A["t"], unit="ms").dt.year
    A["группа"] = A["оборот 24ч $"].fillna(0).map(bucket)
    cols = [f"т{tk}/с{st}" for tk in TAKES for st in STOPS] + \
           [f"разворот15m/с{s}" for s in FLIP_STOPS] + [f"разворот4h/с{s}" for s in FLIP_STOPS]
    out = ["# Supertrend: направление 4h + вход 15m (2025–2026)", "", __doc__.strip(), "",
           f"Сигналов: {len(A)} (2025: {(A['год'] == 2025).sum()}, 2026: {(A['год'] == 2026).sum()}), "
           f"монет: {A.symbol.nunique()}.", "",
           "«ср. %» — средний итог сделки в % цены после комиссии (без плеча), «+%» — доля сделок в плюсе.", ""]
    groups = [("все", A.index == A.index)] + [(n, A["группа"] == n) for _, _, n in BUCKETS] + \
             [("BTC+ETH", A.symbol.isin(["BTCUSDT", "ETHUSDT"]))]
    for yr in (2025, 2026):
        rows = []
        for col in cols:
            r = {"выход": col}
            for name, m in groups:
                v = A[m & (A["год"] == yr)][col].dropna()
                r[f"{name}: ср. %"] = round(v.mean(), 3) if len(v) else np.nan
                r[f"{name}: +%"] = round((v > 0).mean() * 100) if len(v) else np.nan
            rows.append(r)
        out += [f"## {yr}: по обороту монеты", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    big = A[A["оборот 24ч $"] >= 50e6]
    rows = []
    for col in cols:
        for side, nm in ((1, "лонг"), (-1, "шорт")):
            r = {"выход": col, "сторона": nm}
            for yr in (2025, 2026):
                v = big[(big["сторона"] == side) & (big["год"] == yr)][col].dropna()
                r[f"{yr}: ср. %"] = round(v.mean(), 3) if len(v) else np.nan
                r[f"{yr}: n"] = len(v)
            rows.append(r)
    out += ["## Лонг и шорт отдельно (оборот ≥ $50M)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for yr in (2025, 2026):
        for mt in (50e6, 200e6):
            x = A[(A["год"] == yr) & (A["оборот 24ч $"] >= mt)]
            best = sorted(cols, key=lambda c_: -x[c_].mean())[:4]
            for col in best:
                for slots in (4, 2):
                    rows.append({"год": yr, "монеты": f"≥ ${mt / 1e6:.0f}M", "выход": col, "слотов": slots,
                                 **deposit(x, col, slots, f"{yr}-01-01")})
    out += ["## Депозит $100, x2: 4 лучших выхода каждого года (≥ $50M и ≥ $200M), 4 и 2 слота", "",
            "Лучшие выходы выбраны на том же году — смотрите, совпадают ли они в 2025 и 2026.", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    keep = ["symbol", "t", "сторона", "оборот 24ч $"] + cols
    A[keep].to_csv(f"{OUT}/st_mtf_all.csv.gz", index=False)
    with open(f"{OUT}/st_mtf_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
