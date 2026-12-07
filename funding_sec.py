"""
Шорт сразу после выплаты минусового фандинга — ПОСЕКУНДНО (по всем сделкам aggTrades), 07.12.2026.
Вопрос: сколько секунд есть на вход, пока цена ещё не упала.

СОБЫТИЯ (из funding_time): интервал выплат 4 или 8 ч, оборот за сутки ≥ $20M, 2023 – ноябрь 2026.
  Выборка (архив сделок тяжёлый): фандинг ≤ −1% на 8 ч — до 150 случайных выплат в год;
  от −1% до −0,5% — до 60 в год (для сравнения).
ВХОД (шорт по рынку) по цене ПЕРВОЙ СДЕЛКИ не раньше чем через 0 / 1 / 2 / 3 / 5 / 10 / 20 / 30 / 60 с после выплаты
  (режим FS_YEAR: 0 / 0,1 / 0,25 / 0,5 / 0,75 / 1 / 2 / 3 / 5 с; плюс вариант со стопом 3% по сделкам до выхода).
ВЫХОД через 5 минут после выплаты (последняя сделка до этого момента). Комиссия 0,1%. Без стопа.
ДОПОЛНИТЕЛЬНО: цена за 1 мин и за 1 с до выплаты; сколько $ проторговано в первые 5 и 60 секунд (хватит ли ликвидности).
MODE=shard → MODE=combine. FS_YEAR=2026 — все выплаты ≤ −1% за год без выборки + депозит. Живых ботов не трогает.
"""

import datetime as dt
import glob
import io
import os
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst

YEAR = os.environ.get("FS_YEAR")                # задан — все выплаты ≤ −1% за этот год, без выборки
STOP = 3.0
OUT = f"results/funding_sec_{YEAR}" if YEAR else "results/funding_sec"
SEC = 1000
DELAYS = (0, 1, 2, 3, 5, 10, 20, 30, 60)
if YEAR:
    DELAYS = (0, 0.1, 0.25, 0.5, 0.75, 1, 2, 3, 5)  # доли секунды — где окажется бот на сервере
EXIT = 300
FEE = 0.1


def events():
    A = pd.read_csv("results/funding_time/funding_time_all.csv.gz",
                    usecols=["symbol", "t", "фандинг на 8ч %", "интервал ч", "оборот 24ч $"])
    A = A[(A["фандинг на 8ч %"] <= -0.5) & (A["интервал ч"] >= 4) & (A["оборот 24ч $"] >= 20e6)].copy()
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year
    A["сила"] = np.where(A["фандинг на 8ч %"] <= -1, "≤ −1%", "−1…−0,5%")
    if YEAR:
        E = A[(A["год"] == int(YEAR)) & (A["сила"] == "≤ −1%")].reset_index(drop=True)
        E["день"] = pd.to_datetime(E.t, unit="ms").dt.date
        return E
    parts = []
    for (yr, s), g in A.groupby(["год", "сила"]):
        n = 150 if s == "≤ −1%" else 60
        parts.append(g.sample(min(n, len(g)), random_state=7))
    E = pd.concat(parts).reset_index(drop=True)
    E["день"] = pd.to_datetime(E.t, unit="ms").dt.date
    return E


def trades_window(sym, day, wins):
    url = f"{Hst.ARCHIVE}/data/futures/um/daily/aggTrades/{sym}/{sym}-aggTrades-{day:%Y-%m-%d}.zip"
    r = Hst.get(url)
    if r is None or r.status_code != 200:
        return None
    keep = []
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        with z.open(z.namelist()[0]) as f:
            for ch in pd.read_csv(f, header=None, usecols=[1, 2, 5], names=["p", "q", "t"], dtype=str,
                                  chunksize=1_000_000):
                ch = ch[pd.to_numeric(ch.p, errors="coerce").notna()]
                t = ch.t.astype("int64").to_numpy()
                if len(t) and t.max() > 10**14:
                    t = t // 1000
                m = np.zeros(len(t), bool)
                for a, b in wins:
                    m |= (t >= a) & (t < b)
                if m.any():
                    keep.append(pd.DataFrame({"t": t[m], "p": ch.p.astype(float).to_numpy()[m],
                                              "q": ch.q.astype(float).to_numpy()[m]}))
    if not keep:
        return None
    return pd.concat(keep).sort_values("t", kind="stable").reset_index(drop=True)


def day_events(args):
    (sym, day), g = args
    wins = [(int(T) - 70 * SEC, int(T) + (EXIT + 5) * SEC) for T in g.t]
    try:
        D = trades_window(sym, day, wins)
    except Exception as ex:  # noqa: BLE001
        print(sym, day, repr(ex), file=sys.stderr, flush=True)
        return []
    if D is None:
        return []
    t, p, q = D.t.to_numpy(), D.p.to_numpy(), D.q.to_numpy()
    rows = []
    for r in g.itertuples(index=False):
        T = int(r.t)
        i_pre = int(np.searchsorted(t, T)) - 1
        i_ex = int(np.searchsorted(t, T + EXIT * SEC)) - 1
        if i_pre < 0 or i_ex <= i_pre or T - t[i_pre] > 60 * SEC:
            continue
        i_m1 = max(0, int(np.searchsorted(t, T - 60 * SEC)) - 1)
        ex = p[i_ex]
        row = {"symbol": sym, "t": T, "год": r.год, "сила": r.сила, "фандинг 8ч": r._2,
               "цена −1с": p[i_pre], "цена −60с": p[i_m1], "выход 5м": ex,
               "$ первые 5с": float((p * q)[(t >= T) & (t < T + 5 * SEC)].sum()),
               "$ первые 60с": float((p * q)[(t >= T) & (t < T + 60 * SEC)].sum())}
        for d in DELAYS:
            j = int(np.searchsorted(t, T + int(d * SEC)))
            if j >= len(t) or j > i_ex:
                row[f"вход +{d}с"] = np.nan
                continue
            e = p[j]
            row[f"цена +{d}с"] = e
            row[f"вход +{d}с"] = (1 - ex / e) * 100 - FEE
            hit = p[j:i_ex + 1].max() >= e * (1 + STOP / 100)   # стоп по сделкам до выхода
            row[f"вход +{d}с стоп"] = -STOP - FEE if hit else row[f"вход +{d}с"]
        rows.append(row)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    E = events()
    groups = sorted(E.groupby(["symbol", "день"]), key=lambda kv: (kv[0][0], kv[0][1]))[k_::n_]
    print("событий всего", len(E), "файлов в этом шарде", len(groups), flush=True)
    R = []
    with ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(day_events, groups)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(groups)}: событий {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def cell(v):
    v = v.dropna()
    return f"{v.mean():+.2f} ({(v > 0).mean() * 100:.0f}%)" if len(v) else ""


def deposit(x, col, slots, slip=0.0):
    """$100, сложный процент, позиция = депозит / slots × x2. В одну выплату — сначала самый сильный фандинг."""
    x = x.dropna(subset=[col]).sort_values(["t", "фандинг 8ч"])
    eq, peak, mdd, n, curve = 100.0, 100.0, 0.0, 0, []
    for T, g in x.groupby("t", sort=True):
        g = g.drop_duplicates("symbol").head(slots)
        size = eq / slots * 2
        eq += float((size * (g[col] - slip) / 100).sum())
        n += len(g)
        peak = max(peak, eq)
        mdd = max(mdd, (1 - eq / peak) * 100)
        curve.append((T, eq))
    cv = pd.DataFrame(curve, columns=["t", "eq"])
    cv["m"] = pd.to_datetime(cv.t, unit="ms").dt.to_period("M")
    me = cv.groupby("m").eq.last()
    mret = me / me.shift(1).fillna(100) * 100 - 100
    days = max(1.0, (cv.t.max() - pd.Timestamp(f"{YEAR}-01-01").value // 10**6) / 864e5)
    return {"сделок": n, "$100 → $": round(eq, 2), "≈ % в день": round(((eq / 100) ** (1 / days) - 1) * 100, 2),
            "макс. просадка %": round(mdd, 1), "худший месяц %": round(mret.min(), 1),
            "месяцев в плюсе": f"{(mret > 0).sum()} из {len(mret)}"}, mret


def combine_year():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    hk = pd.to_datetime(A.t, unit="ms", utc=True).dt.tz_convert(Hst.KYIV).dt.hour
    n_all = len(A)
    A = A[(hk >= 7) & (hk < 23)].reset_index(drop=True)      # ночь 23:00–07:00 по Киеву не торгуем
    out = [f"# Шорт после выплаты фандинга ≤ −1% — {YEAR} год, все выплаты, депозит", "", __doc__.strip(), "",
           f"Режим FS_YEAR={YEAR}: все выплаты года с фандингом ≤ −1% на 8 ч, интервал 4/8 ч, оборот ≥ $20M "
           "(без выборки). Списание фандинга при раннем входе НЕ учтено.", "",
           f"Выплат с данными: {n_all}; без ночных (23:00–07:00 по Киеву, 07:00 — берём): {len(A)}, "
           f"монет: {A.symbol.nunique()}.", ""]
    rows = []
    for d in DELAYS:
        v = A[f"вход +{d}с"].dropna()
        vs = A[f"вход +{d}с стоп"].dropna() if f"вход +{d}с стоп" in A else v
        rows.append({"вход через": f"{d} с", "сделок": len(v), "ср. %": round(v.mean(), 2),
                     "медиана %": round(v.median(), 2), "в плюсе": f"{(v > 0).mean() * 100:.0f}%",
                     "худшая 1% сделок": round(v.quantile(0.01), 2), "худшая": round(v.min(), 2),
                     f"со стопом {STOP:g}%: ср. %": round(vs.mean(), 2), "стопов": f"{(vs <= -STOP - FEE + 1e-9).mean() * 100:.1f}%"})
    out += ["## Сделка: % цены, без плеча, с комиссией 0,1%, выход через 5 мин", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    rows, months = [], {}
    for slots in (4, 1):
        for d in [x for x in DELAYS if x <= 2]:
            for stop in ("", " стоп"):
                col = f"вход +{d}с{stop}"
                if col not in A:
                    continue
                r0, m = deposit(A, col, slots, 0.0)
                r1, _ = deposit(A, col, slots, 0.1)
                rows.append({"слотов": slots, "вход через": f"{d} с", "стоп": f"{STOP:g}%" if stop else "нет",
                             "сделок": r0["сделок"], "$100 → $": r0["$100 → $"], "≈ % в день": r0["≈ % в день"],
                             "макс. просадка %": r0["макс. просадка %"], "месяцев в плюсе": r0["месяцев в плюсе"],
                             "проск. 0,1%: $100 → $": r1["$100 → $"], "проск. 0,1%: % в день": r1["≈ % в день"],
                             "проск. 0,1%: просадка %": r1["макс. просадка %"]})
                if stop and d in (0.25, 0.5, 1):
                    months[f"{slots} сл., +{d}с, стоп"] = m.round(1)
    out += ["## Депозит $100, сложный процент, x2 (позиция = депозит / слоты × 2)", "",
            "1 слот: в каждую выплату берём одну монету — с самым сильным фандингом. 4 слота — до 4 монет.", "",
            pd.DataFrame(rows).to_markdown(index=False), "",
            "## По месяцам, % к депозиту", "", pd.DataFrame(months).to_markdown(), ""]
    A.to_csv(f"{OUT}/funding_sec_all.csv.gz", index=False)
    with open(f"{OUT}/funding_sec_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


def combine():
    if YEAR:
        return combine_year()
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = A["год"].astype(str)
    out = ["# Шорт после выплаты минусового фандинга — посекундно", "", __doc__.strip(), "",
           f"Событий: {len(A)}, монет: {A.symbol.nunique()}.", "",
           "Ячейка: средний итог % цены (без плеча, с комиссией 0,1%, выход через 5 мин) и доля сделок в плюсе.", ""]
    rows = []
    for s in ("≤ −1%", "−1…−0,5%"):
        for yr in sorted(A["год"].unique()) + ["все"]:
            x = A[(A["сила"] == s) & ((A["год"] == yr) if yr != "все" else True)]
            if not len(x):
                continue
            r = {"фандинг": s, "год": yr, "событий": len(x)}
            for d in DELAYS:
                r[f"+{d}с"] = cell(x[f"вход +{d}с"])
            rows.append(r)
    out += ["## 1. Через сколько секунд после выплаты войти", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for s in ("≤ −1%", "−1…−0,5%"):
        x = A[A["сила"] == s]
        base = x["цена −1с"]
        r = {"фандинг": s, "−60с": round(((1 - x["цена −60с"] / base) * 100).median(), 2)}
        for d in DELAYS:
            r[f"+{d}с"] = round(((1 - x[f"цена +{d}с"] / base) * 100).median(), 2)
        r["+5 мин"] = round(((1 - x["выход 5м"] / base) * 100).median(), 2)
        rows.append(r)
    out += ["## 2. Путь цены (медиана, % ниже цены последней сделки перед выплатой; плюс = цена упала)", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for s in ("≤ −1%", "−1…−0,5%"):
        x = A[A["сила"] == s]
        rows.append({"фандинг": s, "$ за первые 5 с, медиана": round(x["$ первые 5с"].median()),
                     "$ за первые 5 с, 25-й процентиль": round(x["$ первые 5с"].quantile(0.25)),
                     "$ за первую минуту, медиана": round(x["$ первые 60с"].median())})
    out += ["## 3. Ликвидность в момент входа", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/funding_sec_all.csv.gz", index=False)
    with open(f"{OUT}/funding_sec_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
