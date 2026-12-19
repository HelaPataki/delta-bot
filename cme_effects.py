"""CME и крипта: экспирация в последнюю пятницу месяца и понедельник после выходных (19.12.2026).

A. ЭКСПИРАЦИЯ. Месячные фьючерсы CME на BTC рассчитываются по индексу BRR — средней цене с 15:00 до 16:00 по Лондону
   в последнюю пятницу месяца. Смотрим BTC и ETH (фьючерсы Binance, 5-мин свечи) с 2023 года:
   ход 14–15 (до окна), 15–16 (окно расчёта), 16–17 и 16–18 (после), размах в окне — против тех же часов в обычные
   пятницы (контроль). Сделка «против хода окна»: в 16:00 входим против движения 15–16, выход в 17:00 / 18:00.
B. ПОНЕДЕЛЬНИК. Ход выходных = цена при открытии CME (вс 17:00 по Чикаго) к цене закрытия (пт 16:00 по Чикаго).
   Что дальше от открытия CME: через 4 / 12 / 24 ч и до закрытия понедельника (пн 16:00 по Чикаго) — по группам
   хода выходных. Продолжение или откат. Контроль — такой же расчёт посреди недели (вт 16:00 → ср 17:00, дальше
   те же сроки), когда CME торгуется: обычная инерция или откат рынка, без выходных.
   Сделка: «по ходу выходных» и «против» на 24 ч от открытия CME, комиссия 0,1%.
Живых ботов не трогает.
"""
import os
from zoneinfo import ZoneInfo

import pandas as pd

os.environ.setdefault("START", "2023-01-01")
from round_break import klines  # noqa: E402

OUT = "results/cme_effects"
LON, CT = ZoneInfo("Europe/London"), ZoneInfo("America/Chicago")
M5, H = 300_000, 3600_000
FEE = 0.1


def ms(ts):
    return int(ts.timestamp() * 1000)


def last_fridays(start, end):
    out = []
    m = pd.Timestamp(start.year, start.month, 1)
    while m <= end:
        nxt = m + pd.offsets.MonthBegin(1)
        d = nxt - pd.Timedelta(days=1)
        while d.weekday() != 4:
            d -= pd.Timedelta(days=1)
        out.append(d.date())
        m = nxt
    return out


def expiry(k, sym):
    k = k.set_index("open_time")
    start, end = pd.Timestamp("2023-01-01"), pd.Timestamp(k.index.max(), unit="ms")
    lf = set(last_fridays(start, end))
    rows = []
    d = pd.Timestamp("2023-01-06")
    while d < end - pd.Timedelta(days=1):
        day = d.date()
        d += pd.Timedelta(days=7)

        def px(h):
            return k.open.get(ms(pd.Timestamp(day, tz=LON).replace(hour=h)))
        p = {h: px(h) for h in (14, 15, 16, 17, 18)}
        if any(v is None for v in p.values()):
            continue
        w = k.loc[ms(pd.Timestamp(day, tz=LON).replace(hour=15)):ms(pd.Timestamp(day, tz=LON).replace(hour=16)) - M5]
        r = {"монета": sym, "дата": str(day), "год": day.year, "экспирация": day in lf,
             "14–15 %": (p[15] / p[14] - 1) * 100, "15–16 %": (p[16] / p[15] - 1) * 100,
             "16–17 %": (p[17] / p[16] - 1) * 100, "16–18 %": (p[18] / p[16] - 1) * 100,
             "размах 15–16 %": (w.high.max() / w.low.min() - 1) * 100 if len(w) else None}
        sg = -1 if r["15–16 %"] > 0 else 1
        r["против окна до 17 %"] = sg * r["16–17 %"] - FEE
        r["против окна до 18 %"] = sg * r["16–18 %"] - FEE
        rows.append(r)
    return pd.DataFrame(rows)


def monday(k, sym, mid=False):
    k = k.set_index("open_time")
    end = pd.Timestamp(k.index.max(), unit="ms", tz="UTC").tz_convert(CT)
    rows = []
    d = pd.Timestamp("2023-01-06", tz=CT)           # пятница
    while d < end - pd.Timedelta(days=4):
        base = d + pd.Timedelta(days=(-3 if mid else 0))   # контроль: вторник
        d += pd.Timedelta(days=7)
        c_ts = base.normalize().replace(hour=16)
        o_ts = (c_ts + pd.Timedelta(days=(1 if mid else 2))).normalize().replace(hour=17)
        e_ts = (o_ts + pd.Timedelta(days=1)).normalize().replace(hour=16)
        pc, po = k.open.get(ms(c_ts)), k.open.get(ms(o_ts))
        if pc is None or po is None:
            continue
        r = {"монета": sym, "дата": str(c_ts.date()), "год": c_ts.year, "ход выходных %": (po / pc - 1) * 100}
        for hh in (4, 12, 24):
            v = k.open.get(ms(o_ts) + hh * H)
            r[f"+{hh}ч %"] = (v / po - 1) * 100 if v else None
        v = k.open.get(ms(e_ts))
        r["до закрытия пн %"] = (v / po - 1) * 100 if v else None
        if r["+24ч %"] is not None:
            sg = 1 if r["ход выходных %"] > 0 else -1
            r["по ходу 24ч %"] = sg * r["+24ч %"] - FEE
            r["против 24ч %"] = -sg * r["+24ч %"] - FEE
        rows.append(r)
    return pd.DataFrame(rows)


def cell(x):
    x = x.dropna()
    return f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"


def main():
    os.makedirs(OUT, exist_ok=True)
    L = ["# CME и крипта: экспирация и понедельник", "", __doc__.strip(), "",
         "Ячейки: среднее / медиана (доля > 0, n), %.", ""]
    ex, mo, mc = [], [], []
    for sym in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        k5 = klines(sym, "5m")
        ex.append(expiry(k5, sym))
        k1 = klines(sym, "1h")
        mo.append(monday(k1, sym))
        mc.append(monday(k1, sym, mid=True))
    ex, mo, mc = pd.concat(ex), pd.concat(mo), pd.concat(mc)
    ex.to_csv(f"{OUT}/expiry.csv", index=False)
    mo.to_csv(f"{OUT}/monday.csv", index=False)
    mc.to_csv(f"{OUT}/midweek.csv", index=False)
    cols = ["14–15 %", "15–16 %", "16–17 %", "16–18 %", "размах 15–16 %", "против окна до 17 %", "против окна до 18 %"]
    L += ["## A. Экспирация CME (последняя пятница) против обычных пятниц", ""]
    for sym, g in ex.groupby("монета"):
        t = pd.DataFrame({("экспирация" if e else "обычная пятница"): {c: cell(x[c]) for c in cols}
                          for e, x in g.groupby("экспирация")})
        t.loc["|15–16| среднее"] = [f"{x['15–16 %'].abs().mean():.2f}" for _, x in g.groupby("экспирация")]
        L += [f"### {sym}", "", t.to_markdown(), ""]
    e = ex[ex["экспирация"]]
    L += ["Экспирации: «против окна до 18» по годам", "",
          e.groupby(["год", "монета"])["против окна до 18 %"].mean().unstack().round(2).to_markdown(), ""]
    bins = [-100, -3, -1, 1, 3, 100]
    cols2 = ["+4ч %", "+12ч %", "+24ч %", "до закрытия пн %", "по ходу 24ч %", "против 24ч %"]
    L += ["## B. Понедельник после выходных (от открытия CME)", ""]
    for name, d in (("выходные", mo), ("контроль: посреди недели", mc)):
        for sym, g in d.groupby("монета"):
            t = pd.DataFrame({str(b): {c: cell(x[c]) for c in cols2}
                              for b, x in g.groupby(pd.cut(g["ход выходных %"], bins), observed=True)})
            L += [f"### {name} · {sym}", "", t.to_markdown(), ""]
    big = mo[mo["ход выходных %"].abs() >= 3]
    L += ["Выходные с ходом ≥ 3%: «против 24ч» по годам", "",
          big.groupby(["год", "монета"])["против 24ч %"].agg(["mean", "count"]).round(2).to_markdown(), ""]
    open(f"{OUT}/cme_effects_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
