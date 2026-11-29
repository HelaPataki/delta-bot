"""
Толпа в лонгах (L/S ≥ 3) как фильтр для живых стратегий: дельта-лонг и шорт фандинг + OI.
Берём их исторические сделки (как в combo2026), по архиву metrics Binance — L/S толпы и топ-трейдеров
на момент входа, и смотрим результат по группам.
"""

import datetime as dt
import os

import numpy as np
import pandas as pd

import pump_life as PL

DIR = "results/crowd_filter"
H = 3600 * 1000


def trades():
    l = pd.read_csv("results/long_sim/oi_sim_trades.csv.gz")
    l = l[(l.rr == 4.0) & (l.hold_h == 240)].assign(стратегия="лонг (дельта)")
    s = pd.read_csv("results/oi_sim2/oi_sim_trades.csv.gz")
    s = s[s.G1 & (s.fund24 <= -0.2) & (s.oi_chg24 >= 60) & (s.rr == 1.8) & (s.hold_h == 24)].assign(стратегия="шорт (фандинг+OI)")
    d = pd.concat([l, s], ignore_index=True)
    d["net"] = d.pnl_pct + d.funding_pct - 0.1
    return d[["стратегия", "symbol", "entry_time", "net", "result"]].copy()


def main():
    d = trades()
    ls, top = [], []
    for sym, g in d.groupby("symbol"):
        days = set()
        for t in g.entry_time:
            x = dt.datetime.fromtimestamp(int(t) / 1000, dt.timezone.utc).date()
            days |= {x, x - dt.timedelta(days=1)}
        try:
            met = PL.metrics(sym, days)
            A, B = PL.AsOf(met, "glob"), PL.AsOf(met, "top_pos")
            for i, t in g.entry_time.items():
                ls.append((i, A.at(int(t), 3 * H)))
                top.append((i, B.at(int(t), 3 * H)))
        except Exception as e:  # noqa: BLE001
            print(sym, "ошибка", repr(e), flush=True)
    d["толпа L/S"] = pd.Series(dict(ls))
    d["топы L/S"] = pd.Series(dict(top))
    d["год"] = pd.to_datetime(d.entry_time, unit="ms").dt.year
    os.makedirs(DIR, exist_ok=True)
    d.to_csv(f"{DIR}/crowd_trades.csv.gz", index=False)
    out = ["# Толпа в лонгах как фильтр: дельта-лонг и шорт фандинг+OI", "",
           "Результат — % цены на сделку (с фандингом и комиссией), в скобках — доля в плюсе и число сделок.", ""]
    for col, bins in (("толпа L/S", [0, 1, 1.5, 2, 2.5, 3, 99]), ("топы L/S", [0, 1, 1.4, 1.86, 3, 99])):
        for name, g in d.groupby("стратегия"):
            b = pd.cut(g[col], bins)
            rows = []
            for iv in b.cat.categories:
                x = g[b == iv]
                r = {col: f"{iv.left:g}–{iv.right:g}", "всего": f"{x.net.mean():+.2f}% ({(x.net > 0).mean() * 100:.0f}%, {len(x)})" if len(x) else "—"}
                for y in (2025, 2026):
                    z = x[x["год"] == y]
                    r[str(y)] = f"{z.net.mean():+.2f}% ({len(z)})" if len(z) else "—"
                rows.append(r)
            x = g[g[col].isna()]
            if len(x):
                rows.append({col: "нет данных", "всего": f"{x.net.mean():+.2f}% ({len(x)})"})
            out += [f"## {name}: {col}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    open(f"{DIR}/crowd_filter_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    main()
