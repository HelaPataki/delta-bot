"""
Профиль объёма дня: ПРОБОЙ value area вместо отскока (05.12.2026). Все USDT-фьючерсы, 2025–2026, время Киев.

ПРОФИЛЬ — как в bera_vp: 00:00–22:00 по Киеву, 300 строк, Value Area 70% (здесь по 5m-свечам).
СИГНАЛ (с 22:00 до 22:00 следующего дня, первый за окно): две часовые свечи подряд закрылись выше VAH → ЛОНГ,
  две подряд ниже VAL → ШОРТ. Вход по закрытию второй свечи (по рынку).
ВЫХОДЫ (до 48 ч, по 5m; стоп и тейк в одной свече — стоп; комиссия 0,1%), W = ширина value area (VAH − VAL), в % от входа,
  не меньше 1%:
  «1:1»       тейк W, стоп W;
  «тейк 2W»   тейк 2W, стоп W;
  «стоп POC»  тейк W, стоп — возврат к POC.
ФИЛЬТРЫ для сравнения: по цвету Supertrend 1h (ATR 10 × 3) в момент входа — по тренду / против.
МОНЕТЫ: в день сигнала оборот за 24 ч ≥ $20M (группы $20–100M и ≥ $100M).
Депозит: $100, 4 слота, x2, сложный процент. MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import bera_vp as BV
import history as Hst
import pump_life as PL
import supertrend as ST
import tradfi

OUT = "results/vp_break"
KY = ZoneInfo("Europe/Kyiv")
D0 = dt.date(2024, 12, 1)
T0 = pd.Timestamp("2025-01-01", tz=KY)
M5, H1 = 5 * 60 * 1000, 3600 * 1000
ROWS = 300
MIN_PCT = 1.0
FEE = 0.1
HOLD = 48 * 12
MIN_TURN = 20e6
VARS = ("1:1", "тейк 2W", "стоп POC")


def monthly(sym, interval, months):
    today = dt.datetime.now(dt.timezone.utc).date()
    this_month = dt.date(today.year, today.month, 1)
    parts = []
    for m in months:
        if m >= this_month:
            break
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/{interval}/{sym}-{interval}-{m:%Y-%m}.zip")
        if f is not None:
            parts.append(f)
    if not parts:
        return None
    df = pd.concat(parts)
    df = df[pd.to_numeric(df.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
    df.columns = Hst.COLS
    return df.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def kyiv_ms(d, hour):
    return int(dt.datetime(d.year, d.month, d.day, hour, tzinfo=KY).timestamp() * 1000)


def exit_trade(t, h, l, c, i, side, entry, tp_pct, sp_price):
    tp = entry * (1 + side * tp_pct / 100)
    end = min(len(t) - 1, i + HOLD)
    for k in range(i + 1, end + 1):
        if (l[k] <= sp_price) if side > 0 else (h[k] >= sp_price):
            return side * (sp_price / entry - 1) * 100 - FEE, k
        if (h[k] >= tp) if side > 0 else (l[k] <= tp):
            return tp_pct - FEE, k
    return side * (c[end] / entry - 1) * 100 - FEE, end


def coin(sym):
    months = list(Hst.months(D0, dt.datetime.now(dt.timezone.utc).date()))
    d1 = monthly(sym, "1d", months)
    if d1 is None or d1["quote_volume"].max() < MIN_TURN:
        return []
    k = monthly(sym, "5m", months)
    if k is None or len(k) < 5000:
        return []
    t = k.open_time.to_numpy().astype("int64")
    o, h, l, c, v, qv = (k[x].to_numpy(float) for x in ("open", "high", "low", "close", "volume", "quote_volume"))
    turn = pd.Series(qv).rolling(288, min_periods=288).sum().to_numpy()
    g = (t // H1) * H1
    a = k.groupby(g).agg(high=("high", "max"), low=("low", "min"), close=("close", "last"))
    hc = a.close.to_numpy(float)
    ht = a.index.to_numpy().astype("int64")
    hdir = ST.supertrend(a.high.to_numpy(float), a.low.to_numpy(float), hc)
    rows = []
    day = max(pd.Timestamp(t[0], unit="ms", tz=KY).date() + dt.timedelta(days=1), T0.date())
    last = pd.Timestamp(t[-1], unit="ms", tz=KY).date()
    while day < last:
        s, e, nxt = kyiv_ms(day, 0), kyiv_ms(day, 22), kyiv_ms(day + dt.timedelta(days=1), 22)
        i0, i1 = np.searchsorted(t, s), np.searchsorted(t, e)
        day_ = day
        day += dt.timedelta(days=1)
        if i1 - i0 < 250 or not (turn[i1 - 1] >= MIN_TURN):
            continue
        pr = BV.profile(h[i0:i1], l[i0:i1], v[i0:i1], ROWS)
        if pr is None:
            continue
        vah, poc, val = pr
        j0, j1 = np.searchsorted(ht, e), np.searchsorted(ht, nxt)
        sig = None
        for j in range(j0 + 1, j1):
            if hc[j] > vah and hc[j - 1] > vah:
                sig = (j, 1)
                break
            if hc[j] < val and hc[j - 1] < val:
                sig = (j, -1)
                break
        if sig is None:
            continue
        j, side = sig
        tin = int(ht[j] + H1)                                 # закрытие второй часовой свечи
        i = int(np.searchsorted(t, tin)) - 1                  # последняя 5m-свеча этого часа
        if i < 0 or i >= len(t) - 1:
            continue
        entry = c[i]
        w = max((vah - val) / entry * 100, MIN_PCT)
        r = {"symbol": sym, "день": str(day_), "t": tin, "сторона": side, "оборот 24ч $": turn[i1 - 1],
             "W %": round(w, 2), "ST 1h": int(hdir[j]), "до POC %": round(abs(entry - poc) / entry * 100, 2)}
        for var in VARS:
            if var == "1:1":
                tp, sp = w, entry * (1 - side * w / 100)
            elif var == "тейк 2W":
                tp, sp = 2 * w, entry * (1 - side * w / 100)
            else:
                tp, sp = w, poc
                if (side > 0 and poc >= entry) or (side < 0 and poc <= entry):
                    r[var], r[var + " выход"] = np.nan, np.nan
                    continue
            p, kk = exit_trade(t, h, l, c, i, side, entry, tp, sp)
            r[var], r[var + " выход"] = p, int(t[kk]) + M5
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


def deposit(x, col, start, slots=4):
    x = x.dropna(subset=[col]).sort_values(["t", "оборот 24ч $"], ascending=[True, False])
    if x.empty:
        return {"сделок": 0}
    eq, open_, busy, taken, peak, mdd, curve = 100.0, [], set(), 0, 100.0, 0.0, []

    def close_upto(tt):
        nonlocal eq, peak, mdd
        for o_ in sorted([o_ for o_ in open_ if o_[0] <= tt]):
            eq += o_[3] * 2 * o_[2] / 100
            busy.discard(o_[1])
            open_.remove(o_)
            peak = max(peak, eq)
            mdd = max(mdd, (1 - eq / peak) * 100)
            curve.append((o_[0], eq))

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
    days = max(1, (cv.t.max() - pd.Timestamp(start).value // 10**6) / 864e5)
    return {"сделок": taken, "$100 → $": round(eq, 1), "≈ % в день": round(((eq / 100) ** (1 / days) - 1) * 100, 2),
            "макс. просадка %": round(mdd, 1), "месяцев в плюсе": f"{(mret > 0).sum()} из {len(mret)}"}


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = A["день"].str[:4]
    A["по ST"] = A["ST 1h"] == A["сторона"]
    A["группа"] = np.where(A["оборот 24ч $"] >= 100e6, "≥ $100M", "$20–100M")
    out = ["# Пробой value area дневного профиля (2025–2026)", "", __doc__.strip(), "",
           f"Сигналов: {len(A)}, монет: {A.symbol.nunique()}.", "",
           "«ср. %» — средний итог сделки в % цены после комиссии, «+%» — доля в плюсе. «ср. W» — средняя цель, %.", ""]
    rows = []
    for yr in ["все", "2025", "2026"]:
        for grp in ["все", "$20–100M", "≥ $100M"]:
            for sd, nm in ((0, "все"), (1, "лонг"), (-1, "шорт")):
                for flt in ("все", "по ST", "против ST"):
                    x = A
                    if yr != "все":
                        x = x[x["год"] == yr]
                    if grp != "все":
                        x = x[x["группа"] == grp]
                    if sd:
                        x = x[x["сторона"] == sd]
                    if flt == "по ST":
                        x = x[x["по ST"]]
                    elif flt == "против ST":
                        x = x[~x["по ST"]]
                    r = {"год": yr, "монеты": grp, "сторона": nm, "Supertrend": flt, "n": len(x),
                         "ср. W %": round(x["W %"].mean(), 2) if len(x) else np.nan}
                    for var in VARS:
                        vv = x[var].dropna()
                        r[f"{var}: ср. %"] = round(vv.mean(), 3) if len(vv) else np.nan
                        r[f"{var}: +%"] = round((vv > 0).mean() * 100) if len(vv) else np.nan
                    rows.append(r)
    T = pd.DataFrame(rows)
    out += ["## Все монеты, по годам", "", T[(T["монеты"] == "все")].to_markdown(index=False), "",
            "## По обороту монеты (все годы)", "", T[(T["год"] == "все") & (T["монеты"] != "все")].to_markdown(index=False), ""]
    rows = []
    for yr, start in (("2025", "2025-01-01"), ("2026", "2026-01-01")):
        for flt in ("все", "по ST"):
            for var in VARS:
                x = A[A["год"] == yr]
                if flt == "по ST":
                    x = x[x["по ST"]]
                rows.append({"год": yr, "Supertrend": flt, "выход": var, **deposit(x, var, start)})
    out += ["## Депозит $100, 4 слота, x2", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/vp_break_all.csv.gz", index=False)
    with open(f"{OUT}/vp_break_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
