"""
Круглые уровни: реагирует ли цена на них сильнее, чем на «обычные» цены? Идея Анастасии 03.12.2026. Только 2026 год.

УРОВНИ для каждой монеты (по её цене): шаг = 10^порядок цены (для 0,0432 шаг 0,01).
  «крупный»  — 1 × 10^n (0,01 / 0,1 / 1 / 10 …);
  «целый»    — 2…9 × шаг (0,02 / 0,03 … / 0,9 / 2 / 3 …);
  «половина» — 1,5 / 2,5 … 9,5 × шаг (0,015 / 0,025 / 0,45 / 2,5 …);
  «контроль» — НЕкруглые цены того же масштаба: (k + 0,37) и (k + 0,73) × шаг (0,137 / 0,173 / 2,37 / 2,73 …).
  Если круглые уровни ничем не отличаются от контроля — «реакция» просто обычная волатильность.
КАСАНИЕ (1ч-свечи фьючерса, монеты с оборотом ≥ $5M в сутки):
  «сопротивление» — цена подошла к уровню снизу: хай свечи ≥ уровень − 0,2%; за 48 ч до этого уровня не касалась,
  а была ниже него на 3%+ (пришла издалека);
  «поддержка» — зеркально сверху. Одно касание уровня не чаще раза в 48 ч.
ЧТО ДАЛЬШЕ (до 72 ч): что случилось первым — отбой (ушла от уровня назад на X%) или пробой (ушла за уровень на X%),
  X = 2 / 3 / 5%; и насколько глубоко цена «проколола» уровень, прежде чем отбиться.
СДЕЛКА ОТ УРОВНЯ: лимитка ровно на уровне против движения (у сопротивления — шорт, у поддержки — лонг),
  стоп 1 / 2 / 3% за уровнем, тейк 2 / 3 / 5%, до 72 ч. Если в одной свече стоп и тейк — стоп. Комиссия 0,1%.
MODE=shard (SHARD/NSHARDS) → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL
import tradfi

OUT = "results/round_levels"
D0 = dt.date(2025, 12, 1)
T0 = pd.Timestamp("2026-01-01").value // 10**6
TOL, AWAY, LOOK, AHEAD = 0.002, 0.03, 48, 72
XS = (2, 3, 5)
STOPS, TAKES = (1, 2, 3), (2, 3, 5)
FEE = 0.1
STABLE = ("USDC", "FDUSD", "TUSD", "BUSD", "USDP", "DAI", "BTCDOM", "USDE", "XUSD", "RLUSD")


def levels(lo, hi):
    out = []
    for n in range(math.floor(math.log10(lo)) - 1, math.floor(math.log10(hi)) + 1):
        s = 10.0 ** n
        out.append((s, "крупный"))
        for k in range(1, 10):
            if k > 1:
                out.append((k * s, "целый"))
            out.append(((k + 0.5) * s, "половина"))
            out.append(((k + 0.37) * s, "контроль"))
            out.append(((k + 0.73) * s, "контроль"))
    return [(round(v, 12), t) for v, t in out if lo * 0.9 <= v <= hi * 1.1]


def trade(h, l, c, i, L, side, stop, take):
    """Лимитка на уровне L в свече i. side=-1 шорт (сопротивление), +1 лонг (поддержка)."""
    if (side < 0 and h[i] < L) or (side > 0 and l[i] > L):
        return None                           # до уровня не дошла — лимитка не исполнилась
    e = L
    sp = e * (1 - side * stop / 100)
    tp = e * (1 + side * take / 100)
    for k in range(i, min(len(h), i + AHEAD)):
        hit_s = h[k] >= sp if side < 0 else l[k] <= sp
        hit_t = l[k] <= tp if side < 0 else h[k] >= tp
        if k == i:
            hit_t = False                     # в свече касания не знаем порядок — тейк засчитываем со следующей
        if hit_s:
            return -stop - FEE
        if hit_t:
            return take - FEE
    k = min(len(h), i + AHEAD) - 1
    return side * (c[k] / e - 1) * 100 - FEE


def k1h(sym):
    """1h-свечи: месячные файлы, а если месячного ещё нет (прошлый месяц) — дневные."""
    today = dt.datetime.now(dt.timezone.utc).date()
    this_month = dt.date(today.year, today.month, 1)
    urls = []
    for m in Hst.months(D0, today):
        mon = f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/1h/{sym}-1h-{m:%Y-%m}.zip"
        f = PL.zip_csv(mon) if m < this_month else None
        if f is not None:
            urls.append(f)
            continue
        d = m
        while d < today and d < (m + dt.timedelta(days=32)).replace(day=1):
            g = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip")
            if g is not None:
                urls.append(g)
            d += dt.timedelta(days=1)
    if not urls:
        return None
    df = pd.concat(urls)
    df = df[pd.to_numeric(df.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
    df.columns = Hst.COLS
    return df.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def coin(sym):
    k = k1h(sym)
    if k is None or len(k) < 24 * 60:
        return []
    k = k.reset_index(drop=True)
    t = k.open_time.to_numpy().astype("int64")
    h, l, c = (k[x].to_numpy(float) for x in ("high", "low", "close"))
    qv = k["quote_volume"].to_numpy(float) if "quote_volume" in k else np.full(len(k), np.nan)
    turn = pd.Series(qv).rolling(24 * 7, min_periods=24).sum().to_numpy() / 7
    m = t >= T0
    if m.sum() < 24 * 20:
        return []
    rows = []
    hmax = pd.Series(h).rolling(LOOK, min_periods=LOOK).max().shift(1).to_numpy()
    lmin = pd.Series(l).rolling(LOOK, min_periods=LOOK).min().shift(1).to_numpy()
    for L, kind in levels(np.nanmin(l[m]), np.nanmax(h[m])):
        for side, name in ((-1, "сопротивление"), (1, "поддержка")):
            if side < 0:
                touch = (h >= L * (1 - TOL)) & (hmax < L * (1 - TOL)) & (lmin < L * (1 - AWAY))
            else:
                touch = (l <= L * (1 + TOL)) & (lmin > L * (1 + TOL)) & (hmax > L * (1 + AWAY))
            idx = np.where(touch & m)[0]
            last = -10**9
            for i in idx:
                if i - last < LOOK or i + AHEAD > len(h) or not (turn[i] >= 5e6):
                    continue
                last = i
                r = {"symbol": sym, "t": int(t[i]), "уровень": L, "тип": kind, "сторона": name}
                seg_h, seg_l = h[i:i + AHEAD], l[i:i + AHEAD]
                for x in XS:
                    back = L * (1 + side * x / 100)        # отбой: назад от уровня
                    thr = L * (1 - side * x / 100)         # пробой: за уровень
                    jb = np.argmax(seg_l <= back) if side < 0 and (seg_l <= back).any() else \
                        (np.argmax(seg_h >= back) if side > 0 and (seg_h >= back).any() else 10**9)
                    jp = np.argmax(seg_h >= thr) if side < 0 and (seg_h >= thr).any() else \
                        (np.argmax(seg_l <= thr) if side > 0 and (seg_l <= thr).any() else 10**9)
                    if jb == jp == 10**9:
                        res = "ничего"
                    elif jb == jp:
                        res = "неясно"
                    else:
                        res = "отбой" if jb < jp else "пробой"
                    r[f"исход {x}%"] = res
                    if res == "отбой":
                        r[f"прокол до отбоя {x}%"] = ((seg_h[:jb + 1].max() / L - 1) * 100 if side < 0
                                                      else (1 - seg_l[:jb + 1].min() / L) * 100)
                for st in STOPS:
                    for tk in TAKES:
                        r[f"сделка стоп{st} тейк{tk}"] = trade(h, l, c, i, L, side, st, tk)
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
                print(f"{n}/{len(syms)}: касаний {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["месяц"] = pd.to_datetime(A["t"], unit="ms").dt.to_period("M")
    order = ["крупный", "целый", "половина", "контроль"]
    out = ["# Круглые уровни: реакция цены (2026)", "", __doc__.strip(), "",
           f"Касаний: {len(A)}, монет: {A.symbol.nunique()}.", ""]
    for side in ("сопротивление", "поддержка"):
        rows = []
        for kind in order:
            x = A[(A["сторона"] == side) & (A["тип"] == kind)]
            r = {"уровень": kind, "касаний": len(x)}
            for X in XS:
                v = x[f"исход {X}%"]
                dec = v.isin(["отбой", "пробой"])
                r[f"{X}%: отбой из решённых, %"] = round((v[dec] == "отбой").mean() * 100, 1) if dec.any() else np.nan
            p = x["прокол до отбоя 3%"].dropna()
            r["прокол до отбоя 3%: медиана %"] = round(p.median(), 2) if len(p) else np.nan
            r["прокол 75% случаев ≤ %"] = round(p.quantile(0.75), 2) if len(p) else np.nan
            rows.append(r)
        out += [f"## {side.capitalize()}: что первым — отбой или пробой", "",
                pd.DataFrame(rows).to_markdown(index=False), ""]
    tc = [c for c in A.columns if c.startswith("сделка ")]
    rows = []
    for side in ("сопротивление", "поддержка"):
        for c in tc:
            r = {"сторона": side, "сделка": c}
            for kind in order:
                v = A[(A["сторона"] == side) & (A["тип"] == kind)][c].dropna()
                r[f"{kind}: ср %"] = round(v.mean(), 2) if len(v) else np.nan
                r[f"{kind}: в плюсе %"] = round((v > 0).mean() * 100) if len(v) else np.nan
            r["лучший круглый − контроль"] = round(max(r["крупный: ср %"], r["целый: ср %"], r["половина: ср %"])
                                                   - r["контроль: ср %"], 2)
            rows.append(r)
    T = pd.DataFrame(rows).sort_values("лучший круглый − контроль", ascending=False)
    out += ["## Сделка от уровня (лимитка на уровне против движения): круглые против контроля", "",
            T.to_markdown(index=False), ""]
    rows = []
    for (side, kind), x in A.groupby(["сторона", "тип"]):
        for mth, g in x.groupby("месяц"):
            v = g["исход 3%"]
            dec = v.isin(["отбой", "пробой"])
            rows.append({"сторона": side, "тип": kind, "месяц": str(mth),
                         "отбой 3% из решённых, %": round((v[dec] == "отбой").mean() * 100) if dec.any() else np.nan})
    M = pd.DataFrame(rows).pivot_table(index=["сторона", "месяц"], columns="тип", values="отбой 3% из решённых, %")
    out += ["## По месяцам: доля отбоя (3%)", "", M[[c for c in order if c in M.columns]].to_markdown(), ""]
    os.makedirs(OUT, exist_ok=True)
    A.drop(columns="месяц").to_csv(f"{OUT}/round_levels_all.csv.gz", index=False)
    with open(f"{OUT}/round_levels_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:45]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
