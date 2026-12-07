"""
Не-крипта (TradFi: акции, фонды, металлы, сырьё, валюты) — сделка сразу после выплаты фандинга, посекундно. 07.12.2026.
Вопрос: стоит ли их пропускать в фандинг-стратегии, как мы делали до сих пор.

СОБЫТИЯ: все TradFi-фьючерсы Binance (список tradfi.py), выплаты 2025 – ноябрь 2026, интервал 4 или 8 ч.
  Шорт: фандинг ≤ −0,5% на 8 ч (группы −0,5…−1% и ≤ −1%). Лонг: фандинг ≥ +0,3% на 8 ч (группы +0,3…1% и ≥ +1%).
  Оборот за прошлые сутки: ≥ $20M (как у крипты в живом наблюдателе) и отдельно $5–20M.
ВХОД по первой сделке не раньше чем через 0 / 0,1 / 0,25 / 0,5 / 1 / 2 / 3 / 5 с, выход через 5 мин, комиссия 0,1%,
  вариант со стопом 3%. Ночь 23:00–07:00 по Киеву убрана (как в крипто-тестах). Списание фандинга НЕ учтено.
СРАВНЕНИЕ: крипта из прошлых прогонов (шорт ≤ −1% за 2026, лонг ≥ +0,3% за 2025–2026).
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import funding_sec as FS
import history as Hst
import pump_life as PL
import tradfi
import vp_break as VB

OUT = "results/funding_tradfi"
SEC = 1000
DELAYS = (0, 0.1, 0.25, 0.5, 1, 2, 3, 5)
EXIT, FEE, STOP = 300, 0.1, 3.0
D0 = dt.date(2025, 1, 1)


def sym_events(sym):
    fr = []
    end = dt.datetime.now(dt.timezone.utc).date()
    for m in Hst.months(D0, end):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{m:%Y-%m}.zip")
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :3].astype(float)
            f.columns = ["t", "hours", "rate"]
            fr.append(f)
    if not fr:
        return []
    F = pd.concat(fr).drop_duplicates("t").sort_values("t")
    F["rate"] *= 100
    F["rate8"] = F.rate * 8 / F.hours.where(F.hours > 0, 8)
    F["t"] = (F.t // 60_000 * 60_000).astype("int64")
    F = F[(F.hours >= 4) & ((F.rate8 <= -0.5) | (F.rate8 >= 0.3))]
    if F.empty:
        return []
    months = sorted({dt.date(d.year, d.month, 1) for d in pd.to_datetime(F.t, unit="ms")})
    months = sorted(set(months) | {(pd.Timestamp(m) - pd.Timedelta(days=1)).date().replace(day=1) for m in months})
    k = VB.monthly(sym, "1d", months)
    if k is None or k.empty:
        return []
    kt, qv = k.open_time.to_numpy().astype("int64"), k.quote_volume.to_numpy(float)
    rows = []
    for r in F.itertuples(index=False):
        i = int(np.searchsorted(kt, r.t // 86_400_000 * 86_400_000)) - 1     # прошлые полные сутки
        if i < 0:
            continue
        turn = qv[i]
        if turn < 5e6:
            continue
        side = -1 if r.rate8 < 0 else 1
        grp = ("≤ −1%" if r.rate8 <= -1 else "−0,5…−1%") if side < 0 else ("≥ +1%" if r.rate8 >= 1 else "+0,3…1%")
        rows.append({"symbol": sym, "t": int(r.t), "сторона": side, "группа": grp, "фандинг 8ч": r.rate8,
                     "интервал ч": r.hours, "оборот": turn, "день": pd.Timestamp(r.t, unit="ms").date()})
    return rows


def day_events(args):
    (sym, day), g = args
    wins = [(int(T) - 70 * SEC, int(T) + (EXIT + 5) * SEC) for T in g.t]
    try:
        D = FS.trades_window(sym, day, wins)
    except Exception as ex:  # noqa: BLE001
        print(sym, day, repr(ex), file=sys.stderr, flush=True)
        return []
    if D is None:
        return []
    t, p = D.t.to_numpy(), D.p.to_numpy()
    rows = []
    for r in g.itertuples(index=False):
        T, side = int(r.t), int(r.сторона)
        i_pre = int(np.searchsorted(t, T)) - 1
        i_ex = int(np.searchsorted(t, T + EXIT * SEC)) - 1
        if i_pre < 0 or i_ex <= i_pre or T - t[i_pre] > 60 * SEC:
            continue
        ex = p[i_ex]
        row = {"symbol": sym, "t": T, "сторона": "шорт" if side < 0 else "лонг", "группа": r.группа,
               "фандинг 8ч": r._4, "оборот": r.оборот}
        for d in DELAYS:
            j = int(np.searchsorted(t, T + int(d * SEC)))
            if j >= len(t) or j > i_ex:
                continue
            e = p[j]
            v = side * (ex / e - 1) * 100 - FEE
            seg = p[j:i_ex + 1]
            hit = seg.max() >= e * (1 + STOP / 100) if side < 0 else seg.min() <= e * (1 - STOP / 100)
            row[f"+{d}с"] = v
            row[f"+{d}с стоп"] = -STOP - FEE if hit else v
        rows.append(row)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = sorted(tradfi.TRADFI)[k_::n_]
    E = []
    with ThreadPoolExecutor(4) as ex:
        for r in ex.map(sym_events, syms):
            E += r
    E = pd.DataFrame(E)
    print("монет", len(syms), "событий", len(E), flush=True)
    R = []
    if len(E):
        groups = sorted(E.groupby(["symbol", "день"]), key=lambda kv: (kv[0][0], kv[0][1]))
        with ThreadPoolExecutor(3) as ex:
            for n, r in enumerate(ex.map(day_events, groups)):
                R += r
                if n % 20 == 0:
                    print(f"{n}/{len(groups)}: событий {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def table(A, cols):
    rows = []
    for d in DELAYS:
        c = f"+{d}с" + cols
        if c not in A:
            continue
        v = A[c].dropna()
        if not len(v):
            continue
        rows.append({"вход через": f"{d} с", "сделок": len(v), "ср. %": round(v.mean(), 2),
                     "медиана %": round(v.median(), 2), "в плюсе": f"{(v > 0).mean() * 100:.0f}%",
                     "худшая %": round(v.min(), 2)})
    return pd.DataFrame(rows).to_markdown(index=False)


def crypto_ref():
    out = []
    for name, path, cond in (("Крипта, шорт ≤ −1%, 2026", "results/funding_sec_2026/funding_sec_all.csv.gz", None),
                             ("Крипта, лонг ≥ +0,3%, 2025–2026", "results/funding_sec_long/funding_sec_all.csv.gz", 2025)):
        if not os.path.exists(path):
            continue
        C = pd.read_csv(path)
        if cond:
            C = C[C["год"] >= cond]
        hk = pd.to_datetime(C.t, unit="ms", utc=True).dt.tz_convert(Hst.KYIV).dt.hour
        C = C[(hk >= 7) & (hk < 23)]
        r = {"что": name, "сделок": len(C)}
        for d in (0, 0.25, 1, 3):
            c = f"вход +{d}с стоп"
            if c in C:
                r[f"+{d}с ср. %"] = round(C[c].mean(), 2)
                r[f"+{d}с в плюсе"] = f"{(C[c] > 0).mean() * 100:.0f}%"
        out.append(r)
    return out


def combine():
    parts = [pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")]
    parts = [p for p in parts if len(p)]
    A = pd.concat(parts).reset_index(drop=True)
    ts = pd.to_datetime(A.t, unit="ms", utc=True).dt.tz_convert(Hst.KYIV)
    n_all = len(A)
    hk = ts.dt.hour
    nrows = []
    for lbl, x in (("день 07–23", A[(hk >= 7) & (hk < 23)]), ("ночь 23–07", A[(hk < 7) | (hk >= 23)])):
        for side, g in x[x.оборот >= 20e6].groupby("сторона"):
            r = {"когда": lbl, "сторона": side, "сделок": len(g)}
            for d in (0, 0.25, 1, 3):
                r[f"+{d}с ср. %"] = round(g[f"+{d}с стоп"].mean(), 2)
                r[f"+{d}с в плюсе"] = f"{(g[f'+{d}с стоп'] > 0).mean() * 100:.0f}%"
            nrows.append(r)
    A.to_csv(f"{OUT}/funding_tradfi_all_with_night.csv.gz", index=False)
    A = A[(ts.dt.hour >= 7) & (ts.dt.hour < 23)].reset_index(drop=True)
    ts = pd.to_datetime(A.t, unit="ms", utc=True).dt.tz_convert(Hst.KYIV)
    A["выходной"] = ts.dt.weekday >= 5
    A["месяц"] = ts.dt.strftime("%Y-%m")
    out = ["# Не-крипта (TradFi) после выплаты фандинга — посекундно", "", __doc__.strip(), "",
           f"Выплат с данными: {n_all}; без ночных: {len(A)}; монет: {A.symbol.nunique()}.", ""]
    out += ["## День против ночи (оборот ≥ $20M, со стопом 3%)", "", pd.DataFrame(nrows).to_markdown(index=False), ""]
    ref = crypto_ref()
    big = A[A.оборот >= 20e6]
    summ = []
    for (side, grp), g in big.groupby(["сторона", "группа"]):
        r = {"что": f"TradFi, {side} {grp}, оборот ≥ $20M", "сделок": len(g)}
        for d in (0, 0.25, 1, 3):
            c = f"+{d}с стоп"
            r[f"+{d}с ср. %"] = round(g[c].mean(), 2)
            r[f"+{d}с в плюсе"] = f"{(g[c] > 0).mean() * 100:.0f}%"
        summ.append(r)
    out += ["## Главное: TradFi против крипты (со стопом 3%, % цены за сделку, с комиссией)", "",
            pd.DataFrame(summ + ref).to_markdown(index=False), ""]
    for (side, grp), g in A.groupby(["сторона", "группа"]):
        for lbl, x in (("оборот ≥ $20M", g[g.оборот >= 20e6]), ("оборот $5–20M", g[g.оборот < 20e6])):
            if len(x) < 3:
                continue
            out += [f"## {side} {grp}, {lbl}", "", table(x, " стоп"), ""]
            wk = x[~x.выходной]
            we = x[x.выходной]
            if len(we) >= 3 and len(wk) >= 3:
                out += [f"Будни: {len(wk)} сделок, +0,25с со стопом ср. {wk['+0.25с стоп'].mean():+.2f}%; "
                        f"выходные: {len(we)} сделок, ср. {we['+0.25с стоп'].mean():+.2f}%.", ""]
    top = (big.groupby(["сторона", "symbol"])["+0.25с стоп"].agg(["count", "mean"]).round(2)
           .sort_values("count", ascending=False).head(25))
    out += ["## Какие монеты чаще всего (оборот ≥ $20M, вход +0,25 с со стопом)", "", top.to_markdown(), ""]
    mon = big.groupby(["месяц", "сторона"])["+0.25с стоп"].agg(["count", "mean"]).round(2).unstack()
    out += ["## По месяцам (оборот ≥ $20M, вход +0,25 с со стопом)", "", mon.to_markdown(), ""]
    A.to_csv(f"{OUT}/funding_tradfi_all.csv.gz", index=False)
    with open(f"{OUT}/funding_tradfi_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
