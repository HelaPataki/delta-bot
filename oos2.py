"""
Проверка на других годах (05.12.2026): две находки, выбранные на 2026 году, — держатся ли они в 2023–2025?
  1) L3 брать только когда Supertrend на ДНЕВКЕ (ATR 10 × 3, последняя закрытая дневная свеча) зелёный;
  2) быстрые выходы вместо родных: тейк 4% / стоп 4,3%, держим до 72 ч (по 15m-свечам, как в quick2).
Периоды (сигналы берём из уже готовых прогонов):
  2023–2024 — есть только L3 (l3_hourly_2023) и листинг;
  2025      — все 4 стратегии (шорт oi_sim2, дельта-лонг long_sim, L3 l3_hourly, листинг);
  2026      — для сравнения (на нём находки и выбирались).
Депозит: $100, 2 слота по ½, x2 (листинг тоже x2), сложный процент, слот занят до выхода сделки.
Новых сигналов не ищет, живых ботов не трогает.
"""

import datetime as dt
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL
import quick2 as Q2
import supertrend as ST

OUT = "results/oos2"
H = 3600 * 1000
DAY = 24 * H
QX = "т4/с4.3/72ч"
PERIODS = [("2023–2024", "2023-01-01", "2025-01-01"), ("2025", "2025-01-01", "2026-01-01"),
           ("2026", "2026-01-01", "2027-01-01")]


def period(t):
    for name, a, b in PERIODS:
        if pd.Timestamp(a).value // 10**6 <= t < pd.Timestamp(b).value // 10**6:
            return name
    return None


def signals():
    Q2.T0 = pd.Timestamp("2023-01-01").value // 10**6
    d = Q2.signals()
    q = pd.read_csv("results/l3_hourly_2023/trades.csv.gz")
    q = q[(q["тейк/стоп"] == "20/10") & q["капа $M"].between(10, 2000)]
    x = pd.DataFrame({"стратегия": "L3", "монета": q["монета"], "вход": q["вход"].astype("int64"), "сторона": 1,
                      "цена входа": np.nan, "родной итог %": q["pnl %"],
                      "родной выход": (q["вход"] + q["часов"] * H).astype("int64")})
    d = pd.concat([d, x]).drop_duplicates(["стратегия", "монета", "вход"]).reset_index(drop=True)
    d["период"] = d["вход"].map(period)
    return d[d["период"].notna()].reset_index(drop=True)


def month_file(sym, m, this_month, today):
    if m < this_month:
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/15m/{sym}-15m-{m:%Y-%m}.zip")
        if f is not None:
            return [f]
    out, d = [], m
    while d < today and d < (m + dt.timedelta(days=32)).replace(day=1):
        g = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/15m/{sym}-15m-{d:%Y-%m-%d}.zip")
        if g is not None:
            out.append(g)
        d += dt.timedelta(days=1)
    return out


def segments(ts):
    """Непрерывные куски месяцев вокруг сигналов: от −35 дней (разгон дневного ATR) до +4 дней."""
    ms = set()
    for t in ts:
        a = pd.Timestamp(t - 35 * DAY, unit="ms").to_period("M")
        b = pd.Timestamp(t + 4 * DAY, unit="ms").to_period("M")
        ms.update(pd.period_range(a, b, freq="M"))
    ms = sorted(ms)
    segs, cur = [], [ms[0]]
    for m in ms[1:]:
        if m == cur[-1] + 1:
            cur.append(m)
        else:
            segs.append(cur)
            cur = [m]
    segs.append(cur)
    return segs


def coin(args):
    sym, g = args
    today = dt.datetime.now(dt.timezone.utc).date()
    this_month = dt.date(today.year, today.month, 1)
    out = []
    try:
        for seg in segments(g["вход"].to_numpy()):
            parts = []
            for m in seg:
                parts += month_file(sym, dt.date(m.year, m.month, 1), this_month, today)
            if not parts:
                continue
            k = pd.concat(parts)
            k = k[pd.to_numeric(k.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
            k.columns = Hst.COLS
            k = k.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)
            t0, t1 = k.open_time.iloc[0], k.open_time.iloc[-1]
            # дневной Supertrend из 15m
            gd = (k.open_time.astype("int64") // DAY) * DAY
            a = k.groupby(gd).agg(high=("high", "max"), low=("low", "min"), close=("close", "last"),
                                  n=("close", "size"))
            a = a[a.n >= 72]
            dd = ST.supertrend(a.high.to_numpy(float), a.low.to_numpy(float), a.close.to_numpy(float))
            ct = a.index.to_numpy().astype("int64") + DAY
            for idx, r in g.iterrows():
                if not (t0 <= r["вход"] <= t1):
                    continue
                j = np.searchsorted(ct, r["вход"], side="right") - 1
                st1d = int(dd[j]) if j >= 0 else 0
                p = Q2.path(k, int(r["вход"]), int(r["сторона"]), r["цена входа"])
                res = {"idx": idx, "ST 1d": st1d}
                if p is not None:
                    res[QX] = p.get(QX, np.nan)
                    res[QX + " выход"] = p.get(QX + " выход", np.nan)
                out.append(res)
    except Exception as ex:  # noqa: BLE001
        print(sym, "ошибка", repr(ex), flush=True)
    return out


def deposit(x, col, ex_col, start):
    x = x.dropna(subset=[col, ex_col]).sort_values("вход")
    if x.empty:
        return {"сделок": 0}
    eq, open_, busy, taken, peak, mdd, curve = 100.0, [], set(), 0, 100.0, 0.0, []

    def close_upto(tt):
        nonlocal eq, peak, mdd
        for o in sorted([o for o in open_ if o[0] <= tt]):
            eq += o[3] * Q2.LEV * o[2] / 100
            busy.discard(o[1])
            open_.remove(o)
            peak = max(peak, eq)
            mdd = max(mdd, (1 - eq / peak) * 100)
            curve.append((o[0], eq))

    for tt, sym, pnl, ex in zip(x["вход"], x["монета"], x[col], x[ex_col]):
        close_upto(tt)
        if len(open_) >= Q2.SLOTS or sym in busy or eq <= 1:
            continue
        open_.append((ex, sym, pnl, eq / Q2.SLOTS))
        busy.add(sym)
        taken += 1
    close_upto(10**15)
    cv = pd.DataFrame(curve, columns=["t", "eq"])
    cv["m"] = pd.to_datetime(cv.t, unit="ms").dt.to_period("M")
    me = cv.groupby("m").eq.last()
    me = me.reindex(pd.period_range(pd.Timestamp(start).to_period("M"), me.index.max(), freq="M")).ffill().fillna(100)
    mret = me.pct_change().fillna(me.iloc[0] / 100 - 1) * 100
    days = max(1, (cv.t.max() - pd.Timestamp(start).value // 10**6) / DAY)
    return {"сделок": taken, "$100 → $": round(eq, 0), "≈ % в день": round(((eq / 100) ** (1 / days) - 1) * 100, 2),
            "макс. просадка %": round(mdd, 1), "месяцев в плюсе": f"{(mret > 0).sum()} из {len(mret)}"}


def main():
    os.makedirs(OUT, exist_ok=True)
    d = signals()
    print("сигналов:", d.groupby(["период", "стратегия"]).size().to_dict(), flush=True)
    with ThreadPoolExecutor(10) as ex:
        res = [r for part in ex.map(coin, d.groupby("монета")) for r in part]
    p = pd.DataFrame(res).drop_duplicates("idx").set_index("idx")
    d = d.join(p, how="left")
    d["по тренду 1d"] = d["ST 1d"] == d["сторона"]
    d.to_csv(f"{OUT}/oos2_signals.csv.gz", index=False)

    L = ["# Проверка на 2023–2025: фильтр L3 по дневному Supertrend и быстрые выходы", "", __doc__.strip(), ""]
    rows = []
    for (per, s), g in d.groupby(["период", "стратегия"]):
        al, ag = g[g["ST 1d"] == g["сторона"]], g[g["ST 1d"] == -g["сторона"]]
        rows.append({"период": per, "стратегия": s, "сигналов": len(g),
                     "родные: ср. %": round(g["родной итог %"].mean(), 2),
                     "быстрые т4/с4.3: ср. %": round(g[QX].mean(), 2),
                     "по тренду 1d: n": len(al), "по тренду: ср. %": round(al["родной итог %"].mean(), 2),
                     "против 1d: n": len(ag), "против: ср. %": round(ag["родной итог %"].mean(), 2),
                     "нет данных по ценам": int(g[QX].isna().sum())})
    L += ["## 1. Средний итог сделки, % цены", "",
          "«по тренду / против» — родные выходы, сделка по цвету дневного Supertrend или против него.", "",
          pd.DataFrame(rows).to_markdown(index=False), ""]

    l3 = d[d["стратегия"] == "L3"].copy()
    l3["кв"] = pd.to_datetime(l3["вход"], unit="ms").dt.to_period("Q").astype(str)
    q = l3.groupby(["кв", "по тренду 1d"])["родной итог %"].agg(["size", "mean"]).round(2).unstack()
    q.columns = [f"{'по тренду' if b else 'против'}: {'n' if a == 'size' else 'ср. %'}" for a, b in q.columns]
    L += ["## 2. L3 по кварталам: по тренду дневки или против (родные выходы 20/10)", "", q.to_markdown(), ""]

    rows = []
    for per, a, b in PERIODS:
        x = d[d["период"] == per].copy()
        x["L3 по тренду"] = (x["стратегия"] != "L3") | x["по тренду 1d"]
        f = x[x["L3 по тренду"]]
        for name, src, col, exc in (("родные", x, "родной итог %", "родной выход"),
                                    ("родные + фильтр L3", f, "родной итог %", "родной выход"),
                                    ("быстрые т4/с4.3", x, QX, QX + " выход"),
                                    ("быстрые + фильтр L3", f, QX, QX + " выход")):
            rows.append({"период": per, "стратегии": ", ".join(sorted(x["стратегия"].unique())), "выходы": name,
                         **deposit(src, col, exc, a)})
    L += ["## 3. Депозит $100: 2 слота по ½, x2, сложный процент", "",
          "«≈ % в день» — средний рост в день за весь период (со сложным процентом).", "",
          pd.DataFrame(rows).to_markdown(index=False), ""]
    with open(f"{OUT}/oos2_summary.md", "w") as f:
        f.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
