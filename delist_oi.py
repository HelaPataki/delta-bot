"""Делистинг-шорт: правило выхода по росту OI и фильтр первого часа (19.12.2026).

Базовая сделка: шорт фьючерса с открытия часа T+1 ч (T — объявление), стоп 25%, выход за 1 ч до делиста
(не дольше 14 дней). Комиссия 0,1%, фандинг из архива.
ВЫХОД ПО OI: каждый час сделки сравниваем OI (архив metrics, 5 мин) с OI на момент объявления; если рост ≥ порога
(+30 / +50 / +100%) — закрываем на открытии следующего часа. Варианты: проверять с первого часа или только после 6 ч.
ФИЛЬТР 1-го ЧАСА: входим, только если цена за первый час упала хотя бы на 3% (иначе пропуск).
По годам + симуляция 2026 со сложным процентом (4 слота, x2, обычный и половинный размер).
Живых ботов не трогает.
"""
import datetime as dt
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2022-01-01")
import pump_life as PL  # noqa: E402
from spot_listing import load_window  # noqa: E402
from spot_listing2 import funding  # noqa: E402

OUT = "results/delist_short"
H, D, FEE = 3600_000, 86_400_000, 0.1
VARS = [(None, 0)] + [(thr, after) for thr in (30, 50, 100) for after in (0, 6)]


def vname(thr, after):
    return "без выхода по OI" if thr is None else f"OI +{thr}%{' после 6ч' if after else ''}"


def one(e):
    T = int(e["T"])
    k = load_window(e["монета"], T - 2 * D, T + 16 * D)
    if k is None or k.empty:
        return None
    k = k.set_index("open_time")
    te = (T + 2 * H - 1) // H * H
    if te not in k.index:
        return None
    last = int(k.index.max()) + H
    tdel = int(min(e["делист"] if e["делист"] == e["делист"] and e["делист"] else last, last, T + 14 * D))
    t_end = tdel - H
    if t_end <= te:
        return None
    p0 = k.open[te]
    pre = k.loc[:T - H]
    drop1 = (p0 / pre.close.iloc[-1] - 1) * 100 if len(pre) else None
    f = funding(e["монета"], te - D, tdel)
    d0 = dt.datetime.fromtimestamp(T / 1000, dt.timezone.utc).date()
    days = {d0 - dt.timedelta(days=1)} | {d0 + dt.timedelta(days=i) for i in range(int((t_end - T) / D) + 2)}
    m = PL.metrics(e["монета"], days)
    oi = None
    if m is not None and len(m):
        a = m[m.t <= T]
        if len(a):
            oi0 = a.oi.iloc[-1]
            oi = m.set_index("t").oi / oi0 - 1
    w = k.loc[te:t_end - H]
    r = {"монета": e["монета"], "год": pd.to_datetime(T, unit="ms").year, "T": T, "падение 1ч %": drop1,
         "есть OI": oi is not None}
    sl = p0 * 1.25
    for thr, after in VARS:
        ex, tx = None, t_end
        for t, row in w.iterrows():
            if row.high >= sl:
                ex, tx = sl, t + H
                break
            if thr is not None and oi is not None and t + H - te >= after * H:
                o = oi[oi.index <= t + H]
                if len(o) and o.iloc[-1] * 100 >= thr and t + H in k.index:
                    ex, tx = k.open[t + H], t + H
                    break
        if ex is None:
            ex = w.close.iloc[-1] if len(w) else p0
        v = (1 - ex / p0) * 100 - FEE
        if f is not None:
            v += f[(f.t >= te) & (f.t < tx)].r.sum() * 100
        r[vname(thr, after)] = round(v, 2)
        r[vname(thr, after) + " выход"] = int(tx)
    r["вход"] = te
    return r


def sim(x, col, frac):
    x = x.sort_values("вход")
    eq, op, peak, mdd = 100.0, [], 100.0, 0.0
    for a, b, v in zip(x["вход"], x[col + " выход"], x[col]):
        for o in sorted([o for o in op if o[0] <= a]):
            eq += o[2] * 2 * o[1] / 100
            op.remove(o)
            peak, mdd = max(peak, eq), max(mdd, 1 - eq / peak)
        if len(op) >= 4:
            continue
        mm = min((eq - 10) / 4 * frac, eq - sum(o[2] for o in op) - 10.3)
        if mm < 5:
            continue
        op.append((b, v, mm))
    for o in sorted(op):
        eq += o[2] * 2 * o[1] / 100
        peak, mdd = max(peak, eq), max(mdd, 1 - eq / peak)
    return round(eq), round(mdd * 100)


def main():
    ev = pd.read_csv(f"{OUT}/events.csv").to_dict("records")
    with ThreadPoolExecutor(8) as ex:
        rows = [r for r in ex.map(one, ev) if r]
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/oi_exit.csv", index=False)
    cols = [vname(*v) for v in VARS]

    def cell(x):
        x = x.dropna()
        return f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
    L = ["# Делистинг-шорт: выход по OI и фильтр первого часа", "", __doc__.strip(), "",
         f"Сделок: {len(d)}, с данными OI: {int(d['есть OI'].sum())}", ""]
    for title, g in (("Все сделки", d), ("С фильтром 1-го часа (упала ≥ 3%)", d[d["падение 1ч %"] <= -3])):
        tab = []
        for c in cols:
            row = {"вариант": c}
            for y, gy in list(g.groupby("год")) + [("все", g)]:
                row[str(y)] = cell(gy[c])
            x26 = g[g["год"] == 2026]
            row["2026 слож.% (полный / половина), просадка"] = f"${sim(x26, c, 1)[0]} ({sim(x26, c, 1)[1]}%) / " \
                                                             f"${sim(x26, c, .5)[0]} ({sim(x26, c, .5)[1]}%)"
            tab.append(row)
        L += [f"## {title}", "", pd.DataFrame(tab).to_markdown(index=False), ""]
    open(f"{OUT}/oi_exit_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
