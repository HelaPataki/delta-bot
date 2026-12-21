"""Шорт «фандинг + OI» на свежих данных: октябрь – 20 декабря 2026 (21.12.2026, вопрос Анастасии «убрать ли шорт»).

Та же логика, что short_tf.py (проверка на закрытии 4h, вход через 2 мин, стоп +4,3%, тейк −7,74%, 24 ч, комиссия 0,1%),
но к помесячному архиву добавлены дневные файлы текущего месяца:
  • 15m-свечи декабря — из дневного архива;
  • фандинг декабря в помесячном архиве ещё нет → оценка по дневным premiumIndexKlines (1h):
    ставка выплаты ≈ средний премиум за интервал + clamp(0,01%·h/8 − премиум, ±0,05%·h/8), интервал h — как в ноябре.
Сравнение: живые сделки бота (live_results.csv) — по тем же сигналам.
"""
import datetime as dt
import glob
import os

import numpy as np
import pandas as pd

import delta_tf as DT
import history as Hst
import pump_life as PL
import short_tf as S
import vp_break as VB

OUT = "results/short_recent"
S.OUT = DT.OUT = OUT
DT.D0, DT.D1 = dt.date(2026, 10, 1), dt.date(2026, 12, 20)
S.TFS = {"4 ч": S.TFS["4 ч"]}
DEC = dt.date(2026, 12, 1)
_mon = VB.monthly


def days_dec():
    d = DEC
    while d <= DT.D1:
        yield d
        d += dt.timedelta(days=1)


def monthly(sym, interval, months):
    df = _mon(sym, interval, months)
    parts = [] if df is None else [df]
    for d in days_dec():
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/{interval}/{sym}-{interval}-{d:%Y-%m-%d}.zip")
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
            f.columns = Hst.COLS
            parts.append(f)
    if not parts:
        return None
    return pd.concat(parts).drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


VB.monthly = monthly
_fund = S.funding


def funding(sym):
    F = _fund(sym)
    hours = float(F.hours.iloc[-1]) if F is not None and len(F) else 8.0
    hours = hours if hours > 0 else 8.0
    pi = []
    for d in days_dec():
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/premiumIndexKlines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip")
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :5].astype(float)
            f.columns = ["t", "o", "h", "l", "c"]
            pi.append(f)
    if pi:
        P = pd.concat(pi).drop_duplicates("t").sort_values("t")
        step = int(hours * S.H)
        P["slot"] = (P.t // step + 1) * step                     # момент выплаты, к которой относится час
        g = P.groupby("slot").c.mean()
        k = hours / 8
        rate = g + np.clip(0.0001 * k - g, -0.0005 * k, 0.0005 * k)
        E = pd.DataFrame({"t": g.index.astype(float), "hours": hours, "rate": rate.values})
        E["rate8"] = E.rate * 8 / hours
        start = pd.Timestamp(DEC).value // 10**6
        E = E[E.t >= start]
        F = E if F is None else pd.concat([F[F.t < start], E])
    return F


S.funding = funding


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A = A[A.tf == "4 ч"].copy()
    A["месяц"] = pd.to_datetime(A["T"], unit="ms").dt.strftime("%Y-%m")
    A["исход"] = np.select([A["итог %"] <= -S.STOP - S.FEE + 0.05 + A["фандинг %"], A["итог %"] >= S.TAKE - S.FEE - 0.5 + A["фандинг %"]],
                           ["стоп", "тейк"], "время")
    g = A.groupby("месяц")
    t = pd.DataFrame({"сделок": g.size(), "средний %": g["итог %"].mean().round(2),
                      "в плюсе": (g["итог %"].apply(lambda x: (x > 0).mean() * 100)).round(0),
                      "стопов": g["исход"].apply(lambda x: (x == "стоп").sum()), "тейков": g["исход"].apply(lambda x: (x == "тейк").sum()),
                      "фандинг %": g["фандинг %"].mean().round(2), "сумма %": g["итог %"].sum().round(1)})
    L = ["# Шорт «фандинг + OI»: октябрь – 20 декабря 2026", "", __doc__.strip(), "", t.to_markdown(), ""]
    try:
        live = pd.read_csv("live_results.csv")
        live = live[live["стратегия"].astype(str).str.contains("шорт", case=False)]
        L += [f"Живые сделки (live_results.csv): {len(live)}, средняя {live['итог % цены'].mean():+.2f}% цены.", ""]
        A["свеча"] = pd.to_datetime(A["T"], unit="ms", utc=True).dt.tz_convert("Europe/Kyiv").dt.strftime("%Y-%m-%d %H:%M")
        m = live.merge(A[["symbol", "свеча", "итог %"]], left_on=["монета", "свеча сигнала (Киев)"], right_on=["symbol", "свеча"], how="left")
        L += ["Живые против архива (та же свеча):", "", m[["монета", "свеча сигнала (Киев)", "причина", "итог % цены", "итог %"]]
              .rename(columns={"итог %": "архив итог %"}).to_markdown(index=False), ""]
    except Exception as e:  # noqa: BLE001
        L += [f"(сравнение с живыми не вышло: {e})"]
    A.drop(columns=["свеча"], errors="ignore").to_csv(f"{OUT}/short_recent_all.csv.gz", index=False)
    open(f"{OUT}/short_recent_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    {"prep": DT.prep, "combine": combine}.get(os.environ.get("MODE"), S.shard)()
