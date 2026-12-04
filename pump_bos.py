"""
Шорт пампа по слому структуры (идея Анастасии 04.12.2026, пример EVAA): памп растёт ступеньками — новые хаи и
новые минимумы выше прошлых. Пока минимумы не обновляются вниз — только наблюдаем. Как только 4h-свеча закрылась
НИЖЕ последнего минимума перед последним хаем («слом структуры») — сигнал на шорт. Пока без стопа и тейка:
смотрим, что цена делает дальше.

ДАННЫЕ: 4h-свечи всех USDT-перпетуалов Binance (без TradFi и стейблов), 2023-01 … 2026-12.
ПАМП: хай свечи ≥ минимум последних 30 дней × 1,8 (+80%), оборот 7 дней ≥ $2M в сутки (как в post_pump).
  Памп «жив», пока цена не упала до старта × 1,1 и прошло не больше 60 дней с его хая.
МИНИМУМЫ И ХАИ (фракталы): минимум свечи ниже 2 свечей до и 2 после (подтверждается через 2 свечи = 8 ч).
ОПОРНЫЙ МИНИМУМ: последний подтверждённый минимум ПЕРЕД текущим хаем пампа (после старта пампа).
  Новый хай пампа → опорный минимум переносится на последний минимум перед этим хаем (как на графике EVAA).
СИГНАЛ: закрытие 4h-свечи ниже опорного минимума. Вход — открытие следующей 4h-свечи. После сигнала новый
  сигнал по этому пампу — только если цена снова обновит хай пампа и опять сломает структуру.
ЧТО МЕРЯЕМ (без стопа/тейка, «в пользу шорта» = падение цены):
  ход цены через 1 / 3 / 7 / 14 / 30 дней; самое большое падение и самый большой рост против нас за 7 / 14 / 30 дней;
  что раньше: падение на 20 / 30 / 50% или рост на 10 / 20 / 30%.
  СРАВНЕНИЕ (фон): те же пампы, вход в случайные моменты после хая пампа (раз в сутки, без сигнала) —
  чтобы отделить «слом структуры» от того, что после пампа цена и так обычно падает.
MODE=shard (SHARD/NSHARDS) → MODE=combine. Живых ботов не трогает. Фандинг пока не учтён.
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
import premium_spot as PS
import tradfi

OUT = "results/pump_bos"
D0 = dt.date(2022, 12, 1)
T0 = pd.Timestamp("2023-01-01").value // 10**6
BAR = 4 * 3600 * 1000
PER_DAY = 6
RISE, MIN_TURN, K = 0.80, 2e6, 2
HZ = (1, 3, 7, 14, 30)


def k4(sym):
    today = dt.datetime.now(dt.timezone.utc).date()
    this_m = dt.date(today.year, today.month, 1)
    fr = []
    for m in Hst.months(D0, today):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/4h/{sym}-4h-{m:%Y-%m}.zip") if m < this_m else None
        if f is not None:
            fr.append(f)
            continue
        if m < this_m - dt.timedelta(days=40):
            continue
        d = m
        while d < today and d < (m + dt.timedelta(days=32)).replace(day=1):
            g = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/4h/{sym}-4h-{d:%Y-%m-%d}.zip")
            if g is not None:
                fr.append(g)
            d += dt.timedelta(days=1)
    if not fr:
        return None
    df = pd.concat(fr)
    df = df[pd.to_numeric(df.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4, 7]].astype(float)
    df.columns = ["t", "o", "h", "l", "c", "qv"]
    return df.drop_duplicates("t").sort_values("t").reset_index(drop=True)


def outcome(o, h, l, c, j, base):
    """Ход после входа по открытию свечи j (в % цены; минус = цена упала = хорошо для шорта)."""
    e = o[j]
    n = len(o)
    r = dict(base)
    for d in HZ:
        k = j + d * PER_DAY
        r[f"ход {d}д %"] = (o[k] / e - 1) * 100 if k < n else np.nan
    for d in (7, 14, 30):
        k = min(n, j + d * PER_DAY)
        if k - j < d * PER_DAY * 0.9:
            r[f"макс падение {d}д %"] = r[f"макс рост против {d}д %"] = np.nan
            continue
        r[f"макс падение {d}д %"] = (l[j:k].min() / e - 1) * 100
        r[f"макс рост против {d}д %"] = (h[j:k].max() / e - 1) * 100
    k = min(n, j + 30 * PER_DAY)
    for down in (20, 30, 50):
        for up in (10, 20, 30):
            hd = np.where(l[j:k] <= e * (1 - down / 100))[0]
            hu = np.where(h[j:k] >= e * (1 + up / 100))[0]
            a = hd[0] if len(hd) else 10**9
            b = hu[0] if len(hu) else 10**9
            r[f"−{down}% раньше +{up}%"] = np.nan if a == b == 10**9 else float(a < b)
    return r


def coin(sym):
    k = k4(sym)
    if k is None or len(k) < 30 * PER_DAY * 2:
        return []
    t, o, h, l, c, qv = (k[x].to_numpy() for x in ("t", "o", "h", "l", "c", "qv"))
    n = len(t)
    lo30 = pd.Series(l).rolling(30 * PER_DAY, min_periods=20 * PER_DAY).min().to_numpy()
    turn = pd.Series(qv).rolling(7 * PER_DAY, min_periods=3 * PER_DAY).sum().to_numpy() / 7
    # фракталы: минимум свечи i ниже K свечей с каждой стороны; известен на закрытии свечи i+K
    swl = np.zeros(n, bool)
    for i in range(K, n - K):
        if l[i] < l[i - K:i].min() and l[i] <= l[i + 1:i + K + 1].min():
            swl[i] = True
    rows = []
    ev = None
    for i in range(30 * PER_DAY, n - 1):
        if ev is None:
            if t[i] >= T0 and np.isfinite(lo30[i]) and h[i] >= lo30[i] * (1 + RISE) and turn[i] >= MIN_TURN:
                ev = {"L0": lo30[i], "start": i, "peak": i, "P": h[i], "ref": None, "armed": True, "n": 0}
            continue
        if h[i] > ev["P"]:
            ev["P"], ev["peak"] = h[i], i
            ev["armed"] = True
            # последний подтверждённый (к моменту i) минимум после старта пампа и перед новым хаем
            cand = [j for j in range(ev["start"], i - K + 1) if swl[j] and j + K <= i]
            ev["ref"] = l[cand[-1]] if cand else None
            ev["ref_i"] = cand[-1] if cand else None
        if c[i] <= ev["L0"] * 1.1 or i - ev["peak"] > 60 * PER_DAY:
            ev = None
            continue
        if ev["armed"] and ev["ref"] is not None and c[i] < ev["ref"]:
            ev["n"] += 1
            base = {"symbol": sym, "t": int(t[i]), "вид": "сигнал", "сигнал №": ev["n"],
                    "рост пампа %": (ev["P"] / ev["L0"] - 1) * 100,
                    "от хая пампа %": (c[i] / ev["P"] - 1) * 100,
                    "свечей от хая": i - ev["peak"], "опорный минимум ниже хая %": (ev["ref"] / ev["P"] - 1) * 100}
            rows.append(outcome(o, h, l, c, i + 1, base))
            ev["armed"] = False
        elif i > ev["peak"] and (i - ev["peak"]) % PER_DAY == 0:
            base = {"symbol": sym, "t": int(t[i]), "вид": "фон", "сигнал №": 0,
                    "рост пампа %": (ev["P"] / ev["L0"] - 1) * 100,
                    "от хая пампа %": (c[i] / ev["P"] - 1) * 100, "свечей от хая": i - ev["peak"]}
            rows.append(outcome(o, h, l, c, i + 1, base))
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(PS.STABLE)][k_::n_]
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
                print(f"{n}/{len(syms)}: строк {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def rnd(v, k=0):
    return round(v, k) if np.isfinite(v) else np.nan


def summ(x):
    r = {"случаев": len(x)}
    for d in HZ:
        v = x[f"ход {d}д %"].dropna()
        r[f"{d}д: медиана %"] = rnd(v.median(), 1)
        r[f"{d}д: упала, %"] = rnd((v < 0).mean() * 100)
    for d in (7, 30):
        r[f"падение за {d}д (медиана) %"] = rnd(x[f"макс падение {d}д %"].median(), 1)
        r[f"рост против за {d}д (медиана) %"] = rnd(x[f"макс рост против {d}д %"].median(), 1)
    for down, up in ((20, 10), (20, 20), (30, 20), (30, 30), (50, 30)):
        r[f"−{down}% раньше +{up}%"] = rnd(x[f"−{down}% раньше +{up}%"].mean() * 100)
    return pd.Series(r)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A["t"], unit="ms").dt.year
    S, F = A[A["вид"] == "сигнал"], A[A["вид"] == "фон"]
    out = ["# Шорт пампа по слому структуры", "", __doc__.strip(), "",
           f"Сигналов: {len(S)}, монет: {S.symbol.nunique()}; "
           f"фоновых точек: {len(F)}.", ""]
    T = pd.DataFrame({"сигнал (все)": summ(S), "сигнал №1 (первый слом)": summ(S[S["сигнал №"] == 1]),
                      "сигнал №2+": summ(S[S["сигнал №"] >= 2]), "фон (без сигнала)": summ(F)}).T
    out += ["## 1. Что делает цена после сигнала (минус = цена упала = хорошо для шорта)", "", T.to_markdown(), ""]
    rows = []
    for y in (2023, 2024, 2025, 2026):
        for name, x in (("сигнал", S), ("фон", F)):
            z = x[x["год"] == y]
            if len(z):
                s = summ(z)
                rows.append({"год": y, "что": name, "случаев": len(z), "7д медиана %": s["7д: медиана %"],
                             "30д медиана %": s["30д: медиана %"], "−20% раньше +10%": s["−20% раньше +10%"],
                             "−30% раньше +20%": s["−30% раньше +20%"]})
    out += ["## 2. По годам", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    for col, b in (("от хая пампа %", [-100, -60, -40, -25, -15, 0]), ("рост пампа %", [0, 120, 200, 400, 100000]),
                   ("свечей от хая", [-1, 6, 18, 42, 90, 400])):
        z = S.assign(к=pd.cut(S[col], b)).groupby("к", observed=True).apply(summ)
        out += [f"## Сигнал по «{col}»", "",
                z[["случаев", "7д: медиана %", "30д: медиана %", "−20% раньше +10%", "−30% раньше +20%",
                   "рост против за 7д (медиана) %"]].to_markdown(), ""]
    ex = S.copy()
    ex["время"] = pd.to_datetime(ex["t"] + BAR, unit="ms", utc=True).dt.tz_convert("Europe/Kyiv").dt.strftime("%d.%m.%Y %H:%M")
    cols = ["symbol", "время", "рост пампа %", "от хая пампа %", "ход 7д %", "ход 30д %", "макс рост против 7д %"]
    out += ["## Последние 20 сигналов (время — закрытие сигнальной 4h-свечи, Киев)", "",
            ex.sort_values("t").tail(20)[cols].round(1).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.round(3).to_csv(f"{OUT}/pump_bos_all.csv.gz", index=False)
    with open(f"{OUT}/pump_bos_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:40]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
