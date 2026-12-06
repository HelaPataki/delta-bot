"""
Цена вокруг выплаты фандинга (идея 06.12.2026). Все USDT-фьючерсы Binance, 2023–2026, 5-минутки.

СОБЫТИЕ — выплата с экстремальным фандингом (в пересчёте на 8 ч, по модулю): ≥ 0,05% / ≥ 0,1% / ≥ 0,3%.
  Для сравнения — обычные выплаты (|ф| ≤ 0,01%). «Платят лонги» = фандинг плюсовой, «платят шорты» = минусовой.
  Оборот за сутки до выплаты ≥ $5M.
ЧТО МЕРЯЕМ — ход цены в сторону ПРОТИВ платящих (для плюсового фандинга — вниз, для минусового — вверх):
  до выплаты: за 2 ч и за 1 ч до неё; после выплаты: через 5 мин, 15 мин, 1 ч, 2 ч, 4 ч.
СДЕЛКИ (комиссия 0,1% на круг):
  «до»      — встать против платящих за 1 ч до выплаты, выйти за 5 мин до неё (фандинг не получаем);
  «снайпер» — встать против платящих за 5 мин до выплаты, получить фандинг (полную выплату), выйти через 5 / 15 / 60 мин;
  «после»   — встать ЗА платящих сразу после выплаты (они возвращаются), выйти через 1 / 4 ч.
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
import pump_life as PL
import supertrend as ST
import tradfi
import vp_break as VB

OUT = "results/funding_time"
D0 = dt.date(2023, 1, 1)
M5, MIN = 300_000, 60_000
FEE = 0.1
TH = 0.05


def coin(sym):
    fu = PL.funding(sym, D0)
    if fu is None or fu.empty:
        return []
    fr = []
    for m in Hst.months(D0, dt.datetime.now(dt.timezone.utc).date()):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{m:%Y-%m}.zip")
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :3].astype(float)
            f.columns = ["t", "hours", "rate"]
            fr.append(f)
    if not fr:
        return []
    F = pd.concat(fr).drop_duplicates("t").sort_values("t")
    F["rate"] = F.rate * 100                                   # % за выплату
    F["rate8"] = F.rate * 8 / F.hours.where(F.hours > 0, 8)
    F["t"] = (F.t // MIN * MIN).astype("int64")                # время выплаты, округлено до минуты
    ext = F[F.rate8.abs() >= TH]
    if ext.empty:
        return []
    norm = F[F.rate8.abs() <= 0.01]
    norm = norm.sample(min(len(norm), 4 * len(ext) + 20), random_state=1) if len(norm) else norm
    ev = pd.concat([ext.assign(тип="экстремум"), norm.assign(тип="обычная")])
    months = sorted({dt.date(d.year, d.month, 1) for d in pd.to_datetime(ev.t, unit="ms")})
    months = sorted(set(months) | {(pd.Timestamp(m) - pd.Timedelta(days=1)).date().replace(day=1) for m in months})
    k = VB.monthly(sym, "5m", months)
    if k is None or k.empty:
        return []
    t = k.open_time.to_numpy().astype("int64")
    o, c, qv = k.open.to_numpy(float), k.close.to_numpy(float), k.quote_volume.to_numpy(float)
    rows = []
    for r in ev.itertuples(index=False):
        T = int(r.t)
        i = int(np.searchsorted(t, T))                         # первая 5m-свеча с открытием в момент выплаты или позже
        if i < 288 or i + 48 >= len(t) or t[i] - T > M5 or t[i - 24] != T - 24 * M5:
            continue
        turn = qv[i - 288:i].sum()
        if turn < 5e6:
            continue
        p0 = o[i]                                              # цена в момент выплаты
        side = -1 if r.rate > 0 else 1                         # против платящих
        mv = lambda a, b: side * (b / a - 1) * 100
        row = {"symbol": sym, "t": T, "тип": r.тип, "фандинг за выплату %": r.rate, "фандинг на 8ч %": r.rate8,
               "интервал ч": r.hours, "оборот 24ч $": turn,
               "до −2ч": mv(o[i - 24], p0), "до −1ч": mv(o[i - 12], p0),
               "после 5м": mv(p0, o[i + 1]), "после 15м": mv(p0, o[i + 3]), "после 1ч": mv(p0, o[i + 12]),
               "после 2ч": mv(p0, o[i + 24]), "после 4ч": mv(p0, o[i + 48])}
        row["сделка до"] = mv(o[i - 12], o[i - 1]) - FEE
        for lbl, n in (("5м", 1), ("15м", 3), ("60м", 12)):
            row[f"снайпер {lbl}"] = mv(o[i - 1], o[i + n]) + abs(r.rate) - FEE
        for lbl, n in (("1ч", 12), ("4ч", 48)):
            row[f"после за платящих {lbl}"] = -mv(p0, o[i + n]) - FEE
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
                print(f"{n}/{len(syms)}: событий {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year.astype(str)
    a8 = A["фандинг на 8ч %"]
    A["группа"] = np.select([A["тип"] == "обычная", a8.abs() >= 0.3, a8.abs() >= 0.1],
                            ["обычная (|ф| ≤ 0,01%)", "≥ 0,3%", "0,1–0,3%"], "0,05–0,1%")
    A["кто платит"] = np.where(a8 > 0, "лонги", "шорты")
    moves = ["до −2ч", "до −1ч", "после 5м", "после 15м", "после 1ч", "после 2ч", "после 4ч"]
    trades = ["сделка до", "снайпер 5м", "снайпер 15м", "снайпер 60м", "после за платящих 1ч", "после за платящих 4ч"]
    order = ["обычная (|ф| ≤ 0,01%)", "0,05–0,1%", "0,1–0,3%", "≥ 0,3%"]
    out = ["# Цена вокруг выплаты фандинга (2023–2026)", "", __doc__.strip(), "",
           f"Событий: {len(A)} (экстремальных {int((A['тип'] == 'экстремум').sum())}), монет: {A.symbol.nunique()}.", "",
           "Ход цены — средний, % в сторону ПРОТИВ платящих (плюс = цена шла против тех, кто платит).", ""]
    rows = []
    for g in order:
        for who in ("лонги", "шорты"):
            x = A[(A["группа"] == g) & (A["кто платит"] == who)]
            if not len(x):
                continue
            r = {"фандинг (на 8ч)": g, "платят": who, "событий": len(x),
                 "ср. выплата %": round(x["фандинг за выплату %"].abs().mean(), 3)}
            r.update({m: round(x[m].mean(), 3) for m in moves})
            rows.append(r)
    out += ["## Ход цены до и после выплаты", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for g in order:
        for who in ("лонги", "шорты"):
            x = A[(A["группа"] == g) & (A["кто платит"] == who)]
            if not len(x):
                continue
            r = {"фандинг (на 8ч)": g, "платят": who, "событий": len(x)}
            for tr in trades:
                r[tr] = f"{x[tr].mean():+.2f} ({(x[tr] > 0).mean() * 100:.0f}%)"
            rows.append(r)
    out += ["## Сделки: средний итог % (доля в плюсе), с комиссией 0,1%", "",
            "«снайпер» включает полученную выплату фандинга.", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for g in order[1:]:
        for yr in sorted(A["год"].unique()):
            x = A[(A["группа"] == g) & (A["год"] == yr)]
            if not len(x):
                continue
            r = {"фандинг": g, "год": yr, "событий": len(x)}
            for tr in trades:
                r[tr] = round(x[tr].mean(), 2)
            rows.append(r)
    out += ["## Сделки по годам (экстремальные выплаты, обе стороны)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for h in sorted(A["интервал ч"].dropna().unique()):
        x = A[(A["тип"] == "экстремум") & (A["интервал ч"] == h)]
        r = {"интервал выплат, ч": h, "событий": len(x)}
        for tr in trades:
            r[tr] = round(x[tr].mean(), 2) if len(x) else np.nan
        rows.append(r)
    out += ["## По интервалу выплат (экстремальные)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/funding_time_all.csv.gz", index=False)
    with open(f"{OUT}/funding_time_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
