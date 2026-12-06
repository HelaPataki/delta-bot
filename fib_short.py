"""
Шорт от Фибоначчи на «скучных» монетах в нисходящем тренде (идея Анастасии 06.12.2026). Все USDT-фьючерсы, 2022–2026.

КОГДА: на 4h-графике подтвердился фрактал-минимум (лой ниже 5 свечей слева и 5 справа — подтверждение через 5 свечей).
СЕТКА: 1 = последний подтверждённый фрактал-максимум перед этим минимумом, 0 = этот фрактал-минимум
  (между ними цена не опускалась ниже 0). Уровень L = 0 + L × (1 − 0).
УСЛОВИЯ на момент подтверждения минимума:
  • ТРЕНД ВНИЗ за 30 дней: минимумы понижаются — лой последних 10 дней < лоя 10–20 дней назад < лоя 20–30 дней назад;
  • ФАНДИНГ нейтральный: средний за сутки, в пересчёте на 4 ч, по модулю ≤ 0,005% (обычная ставка 0,01% за 8 ч);
    широкий вариант — ≤ 0,05% за 4 ч; для сравнения — без условия;
  • ОБЪЁМ стандартный для монеты: оборот за последние сутки от 0,5× до 1,5× медианы суточного оборота за 30 дней;
  • оборот за сутки ≥ $5M (чтобы монетой можно было торговать).
СДЕЛКА: лимитный шорт на уровне 0,618 (вариант 0,786). Ордер снимаем, если цена ушла ниже 0 или прошло 10 дней.
  Стоп — над уровнем 1 (+0,05%), тейк — уровень 0. По 1h-свечам; стоп и тейк в одной свече — стоп; не дольше 14 дней.
  Комиссия 0,1%. При входе от 0,618 тейк/стоп ≈ 1,6 : 1, от 0,786 ≈ 3,7 : 1.
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import poc_long as PLG
import pump_life as PL
import supertrend as ST
import tradfi
import vp_break as VB

OUT = os.environ.get("OUT_DIR", "results/fib_short")
FROM, TO = os.environ.get("FROM", "2022-01-01"), os.environ.get("TO", "2027-01-01")
D0 = (pd.Timestamp(FROM) - pd.Timedelta(days=45)).date().replace(day=1)
T0, T1 = pd.Timestamp(FROM).value // 10**6, pd.Timestamp(TO).value // 10**6
H, H4, DAY = 3_600_000, 14_400_000, 86_400_000
N = 5
LEVELS = (0.618, 0.786)
WAIT, HOLD = 10 * 24, 14 * 24                    # в 1h-свечах
FEE, MIN_TURN = 0.1, 5e6
first = PLG.first


def trade(h, l, c, i0, lvl, hi, lo):
    """Лимитный шорт на lvl с бара i0. → (результат %, вход t-индекс, выход-индекс) или None."""
    e_end = min(len(c), i0 + WAIT)
    fill = None
    for k in range(i0, e_end):
        if l[k] < lo:                             # ушла ниже 0 — сетка сломана (в одной свече с входом — тоже снимаем)
            return None
        if h[k] >= lvl:
            fill = k
            break
    if fill is None:
        return None
    stop = hi * 1.0005
    if h[fill] >= stop:
        return -(stop / lvl - 1) * 100 - FEE, fill, fill
    end = min(len(c), fill + 1 + HOLD)
    js = first(h[fill + 1:end] >= stop)
    jt = first(l[fill + 1:end] <= lo)
    if js >= 0 and (jt < 0 or js <= jt):
        return -(stop / lvl - 1) * 100 - FEE, fill, fill + 1 + js
    if jt >= 0:
        return (1 - lo / lvl) * 100 - FEE, fill, fill + 1 + jt
    return (1 - c[end - 1] / lvl) * 100 - FEE, fill, end - 1


def coin(sym):
    end = min(dt.datetime.now(dt.timezone.utc).date(), (pd.Timestamp(TO) + pd.Timedelta(days=30)).date())
    months = list(Hst.months(D0, end))
    k4 = VB.monthly(sym, "4h", months)
    if k4 is None or len(k4) < 300 or k4["quote_volume"].max() * 6 < MIN_TURN:
        return []
    k1 = VB.monthly(sym, "1h", months)
    if k1 is None:
        return []
    fu = PL.funding(sym, D0)
    t4 = k4.open_time.to_numpy().astype("int64")
    h4, l4, c4, q4 = (k4[x].to_numpy(float) for x in ("high", "low", "close", "quote_volume"))
    t1 = k1.open_time.to_numpy().astype("int64")
    h1, l1, c1 = (k1[x].to_numpy(float) for x in ("high", "low", "close"))
    turn24 = pd.Series(q4).rolling(6).sum().to_numpy()
    # медиана суточного оборота за 30 дней (по скользящим суткам, сдвиг на сутки назад)
    med30 = pd.Series(turn24).shift(6).rolling(180, min_periods=90).median().to_numpy()
    fh, fl = [], []                               # подтверждённые фракталы: (время подтверждения, индекс)
    for j in range(N, len(t4) - N):
        w = slice(j - N, j + N + 1)
        if h4[j] == h4[w].max() and (h4[j - N:j] < h4[j]).all():
            fh.append(j)
        if l4[j] == l4[w].min() and (l4[j - N:j] > l4[j]).all():
            fl.append(j)
    fh = np.array(fh)
    rows = []
    for j in fl:
        tc = int(t4[j + N] + H4)                  # подтверждение: закрытие 5-й свечи после минимума
        if tc < T0 or tc >= T1:
            continue
        cand = fh[(fh < j) & (fh + N < j + N)]    # максимум до минимума, подтверждён не позже
        if not len(cand):
            continue
        i = int(cand[-1])
        hi, lo = h4[i], l4[j]
        if not hi > lo or l4[i:j].min() < lo:
            continue
        ic = j + N                                # последняя свеча на момент подтверждения
        lows = lambda a, b: l4[(t4 >= tc - b * DAY) & (t4 < tc - a * DAY)]
        w1, w2, w3 = lows(0, 10), lows(10, 20), lows(20, 30)
        if min(len(w1), len(w2), len(w3)) < 30:
            continue
        trend = bool(w1.min() < w2.min() < w3.min())
        if not trend:
            continue
        if not (turn24[ic] >= MIN_TURN):
            continue
        f4 = np.nan
        if fu is not None:
            ff = fu[(fu.t > tc - DAY) & (fu.t <= tc)]
            if len(ff):
                f4 = ff.rate8.mean() / 2
        vr = turn24[ic] / med30[ic] if med30[ic] == med30[ic] and med30[ic] > 0 else np.nan
        base = {"symbol": sym, "t_сетка": tc, "1": hi, "0": lo, "размах %": round((hi / lo - 1) * 100, 2),
                "фандинг за 4ч %": f4, "оборот / медиана 30д": vr, "оборот 24ч $": turn24[ic],
                "close": c4[ic], "год": pd.Timestamp(tc, unit="ms").year}
        i1 = int(np.searchsorted(t1, tc))
        for L in LEVELS:
            lvl = lo + L * (hi - lo)
            if c4[ic] >= lvl:
                continue
            r = trade(h1, l1, c1, i1, lvl, hi, lo)
            row = {**base, "уровень": L, "сработал": r is not None}
            if r:
                p, kf, kx = r
                row.update({"t": int(t1[kf]), "итог %": p, "итог % выход": int(t1[kx]) + H,
                            "стоп %": round((hi * 1.0005 / lvl - 1) * 100, 2)})
            rows.append(row)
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
                print(f"{n}/{len(syms)}: сеток {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = A["год"].astype(str)
    years = sorted(A["год"].unique())
    vol_ok = A["оборот / медиана 30д"].between(0.5, 1.5)
    F = {"фандинг ≤ 0,005%/4ч + объём стандартный": (A["фандинг за 4ч %"].abs() <= 0.005) & vol_ok,
         "фандинг ≤ 0,05%/4ч + объём стандартный": (A["фандинг за 4ч %"].abs() <= 0.05) & vol_ok,
         "только объём стандартный": vol_ok,
         "без условий «скучности» (только тренд вниз)": pd.Series(True, index=A.index)}
    out = ["# Шорт от Фибоначчи 0,618 / 0,786 на «скучных» монетах в нисходящем тренде (2022–2026)", "",
           __doc__.strip(), "", f"Сеток (тренд вниз, оборот ≥ $5M): {len(A)}; монет: {A.symbol.nunique()}.", "",
           "Ячейка: средний итог сделки в % цены после комиссии / сделок / доля тейков.", ""]
    for name, m in F.items():
        rows = []
        for L in LEVELS:
            x = A[m & (A["уровень"] == L) & A["сработал"]]
            r = {"уровень": L, "ордеров": int((m & (A["уровень"] == L)).sum()), "сработало": len(x)}
            for yr in years + ["все"]:
                y = x if yr == "все" else x[x["год"] == yr]
                r[yr] = f"{y['итог %'].mean():+.2f} / {len(y)} / {(y['итог %'] > 0).mean() * 100:.0f}%" if len(y) else ""
            rows.append(r)
        out += [f"## {name}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    main = F["фандинг ≤ 0,005%/4ч + объём стандартный"]
    for yr in years:
        for L in LEVELS:
            for nm, m in (("основной", main), ("без условий", F["без условий «скучности» (только тренд вниз)"])):
                x = A[m & (A["уровень"] == L) & A["сработал"] & (A["год"] == yr)]
                rows.append({"год": yr, "уровень": L, "условия": nm, **PLG.deposit(x, "итог %", f"{yr}-01-01")})
    out += ["## Депозит $100, 4 слота, x2", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/fib_short_all.csv.gz", index=False)
    with open(f"{OUT}/fib_short_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
