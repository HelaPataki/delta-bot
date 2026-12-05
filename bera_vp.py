"""
BERA: Supertrend 1h + профиль объёма дня (идея Анастасии 05.12.2026). Всё время — Киев.

ПРОФИЛЬ: каждый день по 1m-свечам с 00:00 до закрытия часовой свечи 21:00 (то есть 00:00–22:00).
  Объём каждой минутки размазываем поровну по её диапазону low–high. Строк профиля: 300 (как у Анастасии в FRVP), для сравнения
  24 / 50 / 100. POC — строка с наибольшим объёмом, Value Area 70% (VAH — верх, VAL — низ области).
НАПРАВЛЕНИЕ: Supertrend на 1h (ATR 10 × 3, как в TradingView), цвет после закрытия свечи 21:00.
  Красный → ШОРТ от VAH, зелёный → ЛОНГ от VAL. ОСНОВНОЕ условие «цвет» — цвет на конец дня (после свечи 21:00).
  Для интереса отдельно: «смена за день» — только дни, когда цвет сменился в течение дня.
ОРДЕР: условный, ставим в 22:01. Срабатывает, когда цена касается уровня (если перепрыгнула — по цене открытия
  минутки). Не сработал до 22:00 следующего дня — отменяем.
ТЕЙК: POC (минимум 1%); СТОП: на том же расстоянии (1:1) или в 1,5 / 2 раза дальше (1:1,5, 1:2).
  Стоп и тейк в одной минутке — стоп; в минутке входа тейк не засчитываем. Держим до 7 дней. Комиссия 0,1% на круг.
Отдельно смотрим, с какой стороны уровня была цена в 22:00 («нормально»: для шорта ниже VAH, для лонга выше VAL).
"""

import datetime as dt
import os
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL
import supertrend as ST

SYM = os.environ.get("SYMBOL", "BERAUSDT")
OUT = "results/bera_vp"
KY = ZoneInfo("Europe/Kyiv")
D0 = dt.date(2025, 1, 1)
ROWS = (300, 24, 50, 100)
VA = 0.70
MIN_PCT = 1.0
MULTS = (1.0, 1.5, 2.0)            # стоп = тейк × MULT (тейк 1 : стоп 1 / 1,5 / 2)
FEE = 0.1
HOLD_MIN = 7 * 1440


def k1m():
    today = dt.datetime.now(dt.timezone.utc).date()
    this_month = dt.date(today.year, today.month, 1)
    parts = []
    for m in Hst.months(D0, today):
        f = None
        if m < this_month:
            f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{SYM}/1m/{SYM}-1m-{m:%Y-%m}.zip")
        if f is not None:
            parts.append(f)
            continue
        d = m
        while d < today and d < (m + dt.timedelta(days=32)).replace(day=1):
            g = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{SYM}/1m/{SYM}-1m-{d:%Y-%m-%d}.zip")
            if g is not None:
                parts.append(g)
            d += dt.timedelta(days=1)
    df = pd.concat(parts)
    df = df[pd.to_numeric(df.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
    df.columns = Hst.COLS
    return df.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def profile(h, l, v, rows):
    lo, hi = l.min(), h.max()
    if not hi > lo:
        return None
    edges = np.linspace(lo, hi, rows + 1)
    w = edges[1] - edges[0]
    vol = np.zeros(rows)
    a = np.clip(((l - lo) / w).astype(int), 0, rows - 1)
    b = np.clip(((h - lo) / w).astype(int), 0, rows - 1)
    for i in range(len(v)):
        vol[a[i]:b[i] + 1] += v[i] / (b[i] - a[i] + 1)
    p = int(np.argmax(vol))
    up, dn, tot = p, p, vol[p]
    while tot < VA * vol.sum():
        above = vol[up + 1] if up + 1 < rows else -1
        below = vol[dn - 1] if dn - 1 >= 0 else -1
        if above >= below:
            up += 1
            tot += above
        else:
            dn -= 1
            tot += below
    return edges[up + 1], (edges[p] + edges[p + 1]) / 2, edges[dn]       # VAH, POC, VAL


def trade(t, o, h, l, c, i0, i1, side, entry, poc, mult=1.0):
    """Условный ордер на уровне entry, живёт с i0 до i1. Возвращает dict или None, если не сработал."""
    pct = max(abs(poc - entry) / entry * 100, MIN_PCT)
    fill = None
    for k in range(i0, min(i1, len(t))):
        if l[k] <= entry <= h[k]:
            fill, px = k, entry
            break
        if k > i0 and ((c[k - 1] < entry < o[k]) or (c[k - 1] > entry > o[k])):
            fill, px = k, o[k]
            break
    if fill is None:
        return None
    tp = px * (1 + side * pct / 100)
    sp = px * (1 - side * pct * mult / 100)
    end = min(len(t) - 1, fill + HOLD_MIN)
    res, kk = None, end
    for k in range(fill, end + 1):
        if (h[k] >= sp) if side < 0 else (l[k] <= sp):
            res, kk = ("стоп", -pct * mult), k
            break
        if k > fill and ((l[k] <= tp) if side < 0 else (h[k] >= tp)):
            res, kk = ("тейк", pct), k
            break
    if res is None:
        res = ("время", side * (c[end] / px - 1) * 100)
    return {"вход": t[fill], "цена входа": px, "итог %": res[1] - FEE, "выход": res[0],
            "часов": round((t[kk] - t[fill]) / 3.6e6, 1), "тейк/стоп %": round(pct, 2)}


def kyiv_ms(d, hour):
    return int(dt.datetime(d.year, d.month, d.day, hour, tzinfo=KY).timestamp() * 1000)


def main():
    os.makedirs(OUT, exist_ok=True)
    k = k1m()
    t = k.open_time.to_numpy().astype("int64")
    o, h, l, c, v = (k[x].to_numpy(float) for x in ("open", "high", "low", "close", "volume"))
    # 1h-свечи (границы часа в Киеве совпадают с UTC) и Supertrend
    g = (t // 3_600_000) * 3_600_000
    a = k.groupby(g).agg(high=("high", "max"), low=("low", "min"), close=("close", "last"))
    d1 = ST.supertrend(a.high.to_numpy(float), a.low.to_numpy(float), a.close.to_numpy(float))
    ht = a.index.to_numpy().astype("int64")
    dirs = pd.Series(d1, index=ht)

    first = pd.Timestamp(t[0], unit="ms", tz=KY).date() + dt.timedelta(days=1)
    last = pd.Timestamp(t[-1], unit="ms", tz=KY).date()
    rows = []
    day = first
    while day < last:
        s, e = kyiv_ms(day, 0), kyiv_ms(day, 22)
        nxt = kyiv_ms(day + dt.timedelta(days=1), 22)
        i0, i1 = np.searchsorted(t, s), np.searchsorted(t, e)
        if i1 - i0 < 22 * 60 * 0.9:
            day += dt.timedelta(days=1)
            continue
        h21 = e - 3_600_000                                   # часовая свеча 21:00
        if h21 not in dirs.index:
            day += dt.timedelta(days=1)
            continue
        col = int(dirs[h21])
        today_d = dirs[(dirs.index >= s) & (dirs.index <= h21)].to_numpy()
        prev = dirs[dirs.index < s]
        prev_col = int(prev.iloc[-1]) if len(prev) else 0
        seq = np.r_[prev_col, today_d]
        flipped = bool(np.any((seq[1:] == col) & (seq[:-1] == -col)))
        if col == 0:
            day += dt.timedelta(days=1)
            continue
        side = col
        px22 = c[i1 - 1]
        j_end = np.searchsorted(t, nxt)
        for n in ROWS:
            pr = profile(h[i0:i1], l[i0:i1], v[i0:i1], n)
            if pr is None:
                continue
            vah, poc, val = pr
            entry = vah if side < 0 else val
            normal = px22 < vah if side < 0 else px22 > val
            base = {"день": str(day), "строк": n, "сторона": "шорт" if side < 0 else "лонг",
                    "смена за день": flipped, "цена 22:00": px22, "VAH": vah, "POC": poc, "VAL": val,
                    "цена с нужной стороны": normal, "до POC %": round(abs(poc - entry) / entry * 100, 2)}
            for mu in MULTS:
                r = {**base, "стоп ×": mu}
                tr = trade(t, o, h, l, c, i1, j_end, side, entry, poc, mu)
                r["сработал"] = tr is not None
                if tr:
                    tr["вход"] = pd.Timestamp(tr["вход"], unit="ms", tz=KY).strftime("%Y-%m-%d %H:%M")
                    r.update(tr)
                rows.append(r)
        day += dt.timedelta(days=1)

    A = pd.DataFrame(rows)
    A["год"] = A["день"].str[:4]
    A.to_csv(f"{OUT}/bera_vp_trades.csv", index=False)

    def stats(x):
        f = x[x["сработал"]]
        if not len(f):
            return {"дней": len(x), "сделок": 0}
        eq = float(np.prod(1 + f["итог %"].to_numpy() * 2 / 100) * 100)      # весь депозит, x2
        cum = np.cumprod(1 + f["итог %"].to_numpy() * 2 / 100)
        mdd = float(np.max(1 - cum / np.maximum.accumulate(np.r_[1, cum])[1:])) * 100
        return {"дней": len(x), "сделок": len(f), "сработало %": round(len(f) / len(x) * 100),
                "тейков %": round((f["выход"] == "тейк").mean() * 100), "ср. итог %": round(f["итог %"].mean(), 2),
                "сумма %": round(f["итог %"].sum(), 1), "ср. тейк/стоп %": round(f["тейк/стоп %"].mean(), 2),
                "$100 → $ (весь деп., x2)": round(eq), "макс. просадка %": round(mdd, 1)}

    L = [f"# {SYM}: Supertrend 1h + профиль объёма дня, вход от VAH/VAL, тейк POC", "", __doc__.strip(), "",
         f"Данные: {pd.Timestamp(t[0], unit='ms', tz=KY):%Y-%m-%d} — {pd.Timestamp(t[-1], unit='ms', tz=KY):%Y-%m-%d}.", "",
         "Тейк : стоп = 1 : 1 / 1 : 1,5 / 1 : 2 (тейк на POC, минимум 1%; стоп в 1 / 1,5 / 2 раза дальше).",
         "Безубыточность без комиссии: 1:1 — 50% тейков, 1:1,5 — 60%, 1:2 — 67%.", ""]
    for cond, m in (("цвет (основное)", A.index == A.index), ("смена за день", A["смена за день"])):
        rows_ = []
        for n in ROWS:
            for mu in MULTS:
                for yr in ["все"] + sorted(A["год"].unique()):
                    for sd in ("все", "шорт", "лонг"):
                        x = A[m & (A["строк"] == n) & (A["стоп ×"] == mu)]
                        if yr != "все":
                            x = x[x["год"] == yr]
                        if sd != "все":
                            x = x[x["сторона"] == sd]
                        rows_.append({"строк": n, "тейк:стоп": f"1:{mu:g}", "год": yr, "сторона": sd, **stats(x)})
        T = pd.DataFrame(rows_)
        L += [f"## Условие «{cond}» — 300 строк", "", T[T["строк"] == 300].to_markdown(index=False), "",
              f"### «{cond}» — 24 / 50 / 100 строк, все годы", "",
              T[(T["строк"] != 300) & (T["год"] == "все")].to_markdown(index=False), ""]
    rows_ = []
    for n in ROWS:
        for mu in MULTS:
            for nm, val in (("с нужной стороны", True), ("уже за уровнем", False)):
                x = A[(A["строк"] == n) & (A["стоп ×"] == mu) & (A["цена с нужной стороны"] == val)]
                rows_.append({"строк": n, "тейк:стоп": f"1:{mu:g}", "цена в 22:00": nm, **stats(x)})
    L += ["## Где была цена в 22:00 (условие «цвет»)", "", pd.DataFrame(rows_).to_markdown(index=False), ""]
    L += ["Все сделки (для проверки на графике): results/bera_vp/bera_vp_trades.csv", ""]
    with open(f"{OUT}/bera_vp_summary.md", "w") as f:
        f.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
