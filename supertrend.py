"""
Supertrend на 30-минутках (идея Анастасии 05.12.2026). Только 2026 год, все USDT-фьючерсы Binance (без акций/TradFi).

ИНДИКАТОР — как Supertrend в TradingView: ATR 10 (сглаживание RMA, как ta.atr), коэффициент 3, считается по цене
  закрытия 30m-свечи (галочка «дождаться закрытия»).
СИГНАЛ — смена цвета: зелёный (Up Trend) → ЛОНГ, красный (Down Trend) → ШОРТ. Вход по цене закрытия этой свечи.
ВЫХОД:
  а) тейк 1,5%, стоп 1 / 1,5 / 2 / 3%; если не сработало ни то ни другое за 48 ч — закрываем по рынку;
  б) для сравнения: без тейка, выход по обратной смене цвета, с теми же стопами (до 7 дней).
  Если стоп и тейк в одной свече — считаем стоп. Комиссия 0,1% на круг (тейкер вход + выход).
ГРУППЫ по обороту монеты за 24 ч до сигнала: < $10M / $10–50M / $50–200M / ≥ $200M; отдельно BTC и ETH.
ДЕПОЗИТ: $100, 2 слота по ½, плечо x2, сложный процент. Сигналы берём по очереди, пока есть свободный слот
  (одна монета — одна сделка). Если в одной свече несколько сигналов — берём монету с бо́льшим оборотом.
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
import tradfi

OUT = "results/supertrend"
D0 = dt.date(2025, 12, 1)                    # декабрь 2025 — разгон ATR
T0 = pd.Timestamp("2026-01-01").value // 10**6
ATR_N, FACTOR = 10, 3.0
TAKE = 1.5
STOPS = (1, 1.5, 2, 3)
HOLD = 96                                    # 48 ч в 30m-свечах
HOLD_FLIP = 336                              # 7 дней для варианта «до разворота»
FEE = 0.1
LEV, SLOTS = 2, 2
STABLE = ("USDC", "FDUSD", "TUSD", "BUSD", "USDP", "DAI", "BTCDOM", "USDE", "XUSD", "RLUSD")
BUCKETS = [(0, 10e6, "< $10M"), (10e6, 50e6, "$10–50M"), (50e6, 200e6, "$50–200M"), (200e6, 1e15, "≥ $200M")]


def k30(sym):
    """30m-свечи фьючерса: месячные архивы от D0 до последнего полного месяца."""
    today = dt.datetime.now(dt.timezone.utc).date()
    this_month = dt.date(today.year, today.month, 1)
    parts = []
    for m in Hst.months(D0, today):
        if m >= this_month:
            break
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/30m/{sym}-30m-{m:%Y-%m}.zip")
        if f is not None:
            parts.append(f)
    if not parts:
        return None
    df = pd.concat(parts)
    df = df[pd.to_numeric(df.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
    df.columns = Hst.COLS
    return df.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def supertrend(h, l, c, n=ATR_N, f=FACTOR):
    """Как ta.supertrend в Pine. Возвращает направление: +1 зелёный (вверх), −1 красный (вниз), 0 — ещё нет."""
    N = len(c)
    pc = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.vstack([h - l, np.abs(h - pc), np.abs(l - pc)]), axis=0)
    tr[0] = h[0] - l[0]
    atr = np.full(N, np.nan)
    if N <= n:
        return np.zeros(N, int)
    atr[n - 1] = tr[:n].mean()
    for i in range(n, N):
        atr[i] = (atr[i - 1] * (n - 1) + tr[i]) / n
    hl2 = (h + l) / 2
    up_raw, dn_raw = hl2 - f * atr, hl2 + f * atr
    lower, upper = up_raw.copy(), dn_raw.copy()
    d = np.zeros(N, int)
    st_is_upper = True
    for i in range(n, N):
        if i > n:
            lower[i] = up_raw[i] if (up_raw[i] > lower[i - 1] or c[i - 1] < lower[i - 1]) else lower[i - 1]
            upper[i] = dn_raw[i] if (dn_raw[i] < upper[i - 1] or c[i - 1] > upper[i - 1]) else upper[i - 1]
        if i == n:
            d[i] = -1
        elif st_is_upper:
            d[i] = 1 if c[i] > upper[i] else -1
        else:
            d[i] = -1 if c[i] < lower[i] else 1
        st_is_upper = d[i] == -1
    return d


def exit_fixed(h, l, c, i, side, stop):
    """Тейк 1,5 / стоп, вход по close[i], проверяем со свечи i+1. Возвращает (pnl %, свечей)."""
    e = c[i]
    sp, tp = e * (1 - side * stop / 100), e * (1 + side * TAKE / 100)
    end = min(len(c) - 1, i + HOLD)
    for k in range(i + 1, end + 1):
        if (l[k] <= sp) if side > 0 else (h[k] >= sp):
            return -stop - FEE, k - i
        if (h[k] >= tp) if side > 0 else (l[k] <= tp):
            return TAKE - FEE, k - i
    return side * (c[end] / e - 1) * 100 - FEE, end - i


def exit_flip(h, l, c, d, i, side, stop):
    """Без тейка: стоп или обратная смена цвета (выход по close той свечи), не дольше 7 дней."""
    e = c[i]
    sp = e * (1 - side * stop / 100)
    end = min(len(c) - 1, i + HOLD_FLIP)
    for k in range(i + 1, end + 1):
        if (l[k] <= sp) if side > 0 else (h[k] >= sp):
            return -stop - FEE, k - i
        if d[k] == -side:
            return side * (c[k] / e - 1) * 100 - FEE, k - i
    return side * (c[end] / e - 1) * 100 - FEE, end - i


def coin(sym):
    k = k30(sym)
    if k is None or len(k) < 500:
        return []
    t = k.open_time.to_numpy().astype("int64")
    h, l, c = (k[x].to_numpy(float) for x in ("high", "low", "close"))
    qv = k["quote_volume"].to_numpy(float)
    turn = pd.Series(qv).rolling(48, min_periods=48).sum().to_numpy()
    d = supertrend(h, l, c)
    rows = []
    for i in range(ATR_N + 2, len(c) - 1):
        if t[i] < T0 or d[i] == 0 or d[i - 1] == 0 or d[i] == d[i - 1]:
            continue
        side = int(d[i])
        r = {"symbol": sym, "t": int(t[i]) + 30 * 60 * 1000, "сторона": "лонг" if side > 0 else "шорт",
             "оборот 24ч $": turn[i]}
        for st in STOPS:
            p, n = exit_fixed(h, l, c, i, side, st)
            r[f"т1.5/с{st}"], r[f"т1.5/с{st} свечей"] = p, n
            p, n = exit_flip(h, l, c, d, i, side, st)
            r[f"разворот/с{st}"], r[f"разворот/с{st} свечей"] = p, n
        rows.append(r)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(STABLE)][k_::n_]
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


def stats(v):
    v = v.dropna()
    if not len(v):
        return {}
    return {"сделок": len(v), "ср. итог %": round(v.mean(), 3), "в плюсе %": round((v > 0).mean() * 100)}


def deposit(A, col, min_turn):
    """$100, SLOTS слотов по ½ × LEV, сложный процент, одна сделка на монету."""
    x = A[(A["оборот 24ч $"] >= min_turn)].dropna(subset=[col]).copy()
    x["выход"] = x["t"] + x[f"{col} свечей"] * 30 * 60 * 1000
    x = x.sort_values(["t", "оборот 24ч $"], ascending=[True, False])
    if x.empty:
        return {"сделок": 0}
    eq, open_, busy = 100.0, [], set()           # open_: (выход, монета, pnl %, вложено $)
    taken, curve, peak, mdd = 0, [], 100.0, 0.0
    for tt, sym, pnl, ex_t in zip(x["t"].to_numpy(), x["symbol"].to_numpy(), x[col].to_numpy(), x["выход"].to_numpy()):
        for o in sorted([o for o in open_ if o[0] <= tt]):
            eq += o[3] * LEV * o[2] / 100
            busy.discard(o[1])
            open_.remove(o)
            peak = max(peak, eq)
            mdd = max(mdd, (1 - eq / peak) * 100)
            curve.append((o[0], eq))
        if len(open_) >= SLOTS or sym in busy or eq <= 1:
            continue
        open_.append((ex_t, sym, pnl, eq / SLOTS))
        busy.add(sym)
        taken += 1
    for o in sorted(open_):
        eq += o[3] * LEV * o[2] / 100
        peak = max(peak, eq)
        mdd = max(mdd, (1 - eq / peak) * 100)
        curve.append((o[0], eq))
    cv = pd.DataFrame(curve, columns=["t", "eq"])
    cv["день"] = pd.to_datetime(cv.t, unit="ms", utc=True).dt.tz_convert(Hst.KYIV).dt.date
    de = cv.groupby("день").eq.last()
    days = pd.date_range(pd.Timestamp("2026-01-01"), pd.Timestamp(max(de.index)), freq="D").date
    de = de.reindex(days).ffill().fillna(100.0)
    dr = de.pct_change().fillna(de.iloc[0] / 100 - 1) * 100
    return {"сделок": taken, "$100 → $": round(eq, 1), "средний % в день": round(dr.mean(), 2),
            "дней ≥ +4%": f"{(dr >= 4).mean() * 100:.0f}%", "дней ≤ −4%": f"{(dr <= -4).mean() * 100:.0f}%",
            "макс. просадка %": round(mdd, 1)}


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["группа"] = A["оборот 24ч $"].fillna(0).map(bucket)
    A["месяц"] = pd.to_datetime(A["t"], unit="ms").dt.to_period("M").astype(str)
    cols = [f"т1.5/с{s}" for s in STOPS] + [f"разворот/с{s}" for s in STOPS]
    out = ["# Supertrend (ATR 10, коэф. 3) на 30m, 2026", "", __doc__.strip(), "",
           f"Сигналов: {len(A)}, монет: {A.symbol.nunique()}.", "",
           "Безубыточность для тейк 1,5%: при стопе 1% нужно ≥ 44% тейков, 1,5% — ≥ 53%, 2% — ≥ 60%, 3% — ≥ 69%",
           "(с учётом комиссии). «ср. итог %» — средний результат сделки в % цены после комиссии, без плеча.", ""]

    rows = []
    for col in cols:
        for side in ("лонг", "шорт", "все"):
            x = A if side == "все" else A[A["сторона"] == side]
            rows.append({"выход": col, "сторона": side, **stats(x[col])})
    out += ["## 1. Все монеты", "", pd.DataFrame(rows).to_markdown(index=False), ""]

    rows = []
    groups = [(name, A[A["группа"] == name]) for _, _, name in BUCKETS]
    groups += [("BTC", A[A.symbol == "BTCUSDT"]), ("ETH", A[A.symbol == "ETHUSDT"])]
    for col in cols:
        r = {"выход": col}
        for name, x in groups:
            s = stats(x[col])
            r[f"{name}: ср. %"] = s.get("ср. итог %")
            r[f"{name}: +%"] = s.get("в плюсе %")
            r[f"{name}: n"] = s.get("сделок")
        rows.append(r)
    out += ["## 2. По обороту монеты (и BTC / ETH отдельно)", "",
            "«ср. %» — средний итог сделки, «+%» — доля сделок в плюсе, «n» — сделок.", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]

    best = max(cols, key=lambda c_: A[A["оборот 24ч $"] >= 50e6][c_].mean())
    M = A[A["оборот 24ч $"] >= 50e6].groupby(["месяц"])[[f"т1.5/с{s}" for s in STOPS] + [best]].mean().round(3)
    M = M.loc[:, ~M.columns.duplicated()]
    out += ["## 3. По месяцам (монеты с оборотом ≥ $50M), ср. итог сделки %", "", M.to_markdown(), ""]

    rows = []
    for mt in (10e6, 50e6, 200e6):
        for col in cols:
            rows.append({"монеты": f"оборот ≥ ${mt / 1e6:.0f}M", "выход": col, **deposit(A, col, mt)})
    out += ["## 4. Депозит $100: 2 слота по ½, плечо x2, сложный процент", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]

    os.makedirs(OUT, exist_ok=True)
    A.drop(columns=["месяц"]).to_csv(f"{OUT}/supertrend_all.csv.gz", index=False)
    with open(f"{OUT}/supertrend_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
