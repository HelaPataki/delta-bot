"""
Смена интервала фандинга (идея 07.12.2026). USDT-фьючерсы Binance, 2023 – ноябрь 2026.

СОБЫТИЕ: Binance сократил интервал выплат (8 → 4 ч, 8 → 1 ч, 4 → 1 ч и т. п.). Обычно так бывает, когда фандинг упёрся
  в предел — толпа сильно перекошена в одну сторону. Момент события — первая выплата по новому интервалу
  (к этому времени о смене уже точно известно; анонс бывает раньше). Отдельно для сравнения — возврат к длинному интервалу.
КТО ПЛАТИТ: знак фандинга в момент события (плюс — платят лонги, минус — шорты).
ЧТО МЕРЯЕМ: ход цены от события через 4 ч, 1, 3, 7, 14 дней — в сторону ПРОТИВ платящих (плюс = толпа ошиблась).
СДЕЛКИ (комиссия 0,1%): против платящих и за платящих (по тренду), держим 1 / 3 / 7 дней, без стопа и со стопом 15%.
  Фандинг за время сделки учтён (сумма реальных выплат; против платящих — получаем, за платящих — платим).
  Оборот монеты за сутки до события ≥ $5M. Повторное сокращение по той же монете раньше чем через 3 дня — не считаем.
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

OUT = "results/funding_interval"
D0 = dt.date(2023, 1, 1)
H, MIN, DAY = 3_600_000, 60_000, 86_400_000
FEE, STOP = 0.1, 15.0
HOLDS = (1, 3, 7)
MOVES = (("4ч", 4), ("1д", 24), ("3д", 72), ("7д", 168), ("14д", 336))


def coin(sym):
    fr = []
    for m in Hst.months(D0, dt.datetime.now(dt.timezone.utc).date()):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{m:%Y-%m}.zip")
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :3].astype(float)
            f.columns = ["t", "hours", "rate"]
            fr.append(f)
    if not fr:
        return []
    F = pd.concat(fr).drop_duplicates("t").sort_values("t").reset_index(drop=True)
    F["t"] = (F.t // MIN * MIN).astype("int64")
    gap = F.t.diff() / H
    F["hours"] = F.hours.where(F.hours > 0, gap.round())          # на всякий случай: интервал по разнице времени
    F["rate"] = F.rate * 100
    F["rate8"] = F.rate * 8 / F.hours.where(F.hours > 0, 8)
    hrs = F.hours.to_numpy()
    ev = []
    last_short = -10**15
    for i in range(1, len(F)):
        if not (hrs[i] > 0 and hrs[i - 1] > 0) or hrs[i] == hrs[i - 1]:
            continue
        kind = "сократили" if hrs[i] < hrs[i - 1] else "вернули длинный"
        T = int(F.t.iloc[i])
        if kind == "сократили":
            if T - last_short < 3 * DAY:
                continue
            last_short = T
        ev.append((T, kind, f"{int(hrs[i - 1])}→{int(hrs[i])}", F.rate8.iloc[i], F.rate8.iloc[max(0, i - 3):i + 1].mean()))
    if not ev:
        return []
    months = sorted({(pd.Timestamp(T, unit="ms") + pd.Timedelta(days=d)).date().replace(day=1)
                     for T, *_ in ev for d in (-2, 0, 15)})
    k = VB.monthly(sym, "1h", months)
    if k is None or k.empty:
        return []
    t = k.open_time.to_numpy().astype("int64")
    o, h, l, c, qv = (k[x].to_numpy(float) for x in ("open", "high", "low", "close", "quote_volume"))
    ft, frate = F.t.to_numpy(), F.rate.to_numpy()
    rows = []
    for T, kind, change, r8, r8avg in ev:
        i = int(np.searchsorted(t, T))
        if i < 24 or i >= len(t) or t[i] != T:
            continue
        turn = qv[i - 24:i].sum()
        if turn < 5e6:
            continue
        side = -1 if r8 > 0 else 1                                  # против платящих
        e = o[i]
        row = {"symbol": sym, "t": T, "тип": kind, "смена": change, "фандинг 8ч": r8, "фандинг 8ч (4 выпл.)": r8avg,
               "кто платит": "лонги" if r8 > 0 else "шорты", "оборот 24ч $": turn}
        for lbl, n in MOVES:
            row[f"ход {lbl}"] = side * (c[i + n - 1] / e - 1) * 100 if i + n - 1 < len(c) else np.nan
        for d in HOLDS:
            j = i + 24 * d
            if j > len(c):
                continue
            seg = slice(i, j)
            # фандинг внутри сделки: выплаты в (T, T + d дней]
            a, b = np.searchsorted(ft, T, side="right"), np.searchsorted(ft, T + d * DAY, side="right")
            fsum = frate[a:b].sum()                                  # плюс — платят лонги
            raw = side * (c[j - 1] / e - 1) * 100
            fund_against = -side * fsum                              # против платящих — получаем фандинг
            row[f"против {d}д"] = raw + fund_against - FEE
            row[f"за {d}д"] = -raw - fund_against - FEE
            # стоп: фандинг считаем только до момента стопа
            hs, ls_ = h[seg], l[seg]
            hit_a = np.where(hs >= e * (1 + STOP / 100))[0] if side < 0 else np.where(ls_ <= e * (1 - STOP / 100))[0]
            hit_w = np.where(ls_ <= e * (1 - STOP / 100))[0] if side < 0 else np.where(hs >= e * (1 + STOP / 100))[0]
            fund_upto = lambda k: -side * frate[a:np.searchsorted(ft, int(t[i + k]) + H, side="right")].sum()
            row[f"против {d}д стоп"] = (-STOP - FEE + fund_upto(hit_a[0])) if len(hit_a) else row[f"против {d}д"]
            row[f"за {d}д стоп"] = (-STOP - FEE - fund_upto(hit_w[0])) if len(hit_w) else row[f"за {d}д"]
        rows.append(row)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(ST.STABLE)][k_::n_]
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


def cell(v):
    v = v.dropna()
    return f"{v.mean():+.2f} ({(v > 0).mean() * 100:.0f}%)" if len(v) else ""


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year.astype(str)
    S = A[A["тип"] == "сократили"]
    out = ["# Смена интервала фандинга: что делает цена", "", __doc__.strip(), "",
           f"Событий «сократили»: {len(S)} (монет {S.symbol.nunique()}); «вернули длинный»: {int((A['тип'] != 'сократили').sum())}.", "",
           "Ход цены — средний, % в сторону ПРОТИВ платящих. Сделки: средний итог % цены (доля в плюсе), с комиссией и фандингом.", ""]
    rows = []
    for (typ, who), x in A.groupby(["тип", "кто платит"]):
        r = {"тип": typ, "платят": who, "событий": len(x)}
        for lbl, _ in MOVES:
            r[f"ход {lbl}"] = round(x[f"ход {lbl}"].mean(), 2)
        rows.append(r)
    out += ["## 1. Ход цены после события", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    trades = [f"{s} {d}д{st}" for s in ("против", "за") for d in HOLDS for st in ("", " стоп")]
    rows = []
    for who in ("лонги", "шорты"):
        for yr in sorted(S["год"].unique()) + ["все"]:
            x = S[(S["кто платит"] == who) & ((S["год"] == yr) if yr != "все" else True)]
            if not len(x):
                continue
            r = {"платят": who, "год": yr, "событий": len(x)}
            for tr in trades:
                r[tr] = cell(x[tr])
            rows.append(r)
    out += ["## 2. Сделки после сокращения интервала, по годам", "",
            "«против» — против платящих (платят лонги → шорт); «за» — по тренду, вместе с толпой. Стоп 15%.", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for (chg, who), x in S.groupby(["смена", "кто платит"]):
        if len(x) < 10:
            continue
        r = {"смена": chg, "платят": who, "событий": len(x)}
        for tr in ("против 1д", "против 3д", "за 1д", "за 3д"):
            r[tr] = cell(x[tr])
        rows.append(r)
    out += ["## 3. По виду смены (от 10 событий)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    S = S.copy()
    S["сила"] = pd.cut(S["фандинг 8ч"].abs(), [0, 0.3, 1, 1e9], labels=["< 0,3%", "0,3–1%", "≥ 1%"])
    rows = []
    for (g, who), x in S.groupby(["сила", "кто платит"], observed=True):
        r = {"|фандинг| на 8ч": g, "платят": who, "событий": len(x)}
        for tr in ("против 1д", "против 3д", "против 7д стоп", "за 1д", "за 3д", "за 7д стоп"):
            r[tr] = cell(x[tr])
        rows.append(r)
    out += ["## 4. По силе фандинга в момент смены", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    S["вход"] = pd.to_datetime(S.t, unit="ms")
    P = S[S["кто платит"] == "шорты"]
    rows = []
    for d in HOLDS:
        for st in ("", " стоп"):
            v = P[f"против {d}д{st}"].dropna()
            rows.append({"лонг (платят шорты)": f"{d}д{' стоп 15%' if st else ''}", "сделок": len(v),
                         "среднее %": round(v.mean(), 2), "медиана %": round(v.median(), 2), "в плюсе": f"{(v > 0).mean() * 100:.0f}%",
                         "доля прибыли от 10 лучших": f"{v.nlargest(10).sum() / v.sum() * 100:.0f}%" if v.sum() > 0 else "—"})
    out += ["## 5. Лонг после сокращения интервала (платят шорты): среднее против медианы", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]

    def sim(x, col, d, slots, lev):
        x = x.dropna(subset=[col]).sort_values("вход")
        eq, peak, mdd, op, n = 100.0, 100.0, 0.0, [], 0
        for _, e in x.iterrows():
            for o in sorted(op):
                if o[0] <= e["вход"]:
                    eq += o[1]
                    op.remove(o)
                    peak = max(peak, eq)
                    mdd = max(mdd, 1 - eq / peak)
            if len(op) >= slots or any(o[2] == e.symbol for o in op):
                continue
            op.append((e["вход"] + pd.Timedelta(days=d), eq / slots * lev * max(e[col], -100 / lev) / 100, e.symbol))
            n += 1
        for o in sorted(op):
            eq += o[1]
            peak = max(peak, eq)
            mdd = max(mdd, 1 - eq / peak)
        return n, round(eq), round(mdd * 100)

    rows = []
    for yr in ("2025", "2026"):
        for d in (3, 7):
            for st in ("", " стоп"):
                for lev in (1, 2):
                    n, eq, m = sim(P[P["год"] == yr], f"против {d}д{st}", d, 4, lev)
                    rows.append({"год": yr, "держим": f"{d}д", "стоп": "15%" if st else "нет", "плечо": f"x{lev}",
                                 "сделок": n, "$100 → $": eq, "просадка %": m})
    out += ["## 6. Депозит: только этот лонг, $100, 4 слота, сложный процент (каждый год с нуля)", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/funding_interval_all.csv.gz", index=False)
    with open(f"{OUT}/funding_interval_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
