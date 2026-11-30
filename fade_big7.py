"""
Шорт на угасании пампа у крупных монет: перебор стопов и сроков — ВХОД РОВНО В 07:00 ПО КИЕВУ (зимой и летом),
по часовым свечам. Остальное как в fade_big.py.

Шорт на угасании пампа у крупных монет: перебор стопов и сроков.

События — из vol_fade (угасание ≤33%: объём к капе упал до трети от максимума с начала пампа, всё по прошлому),
только где средний оборот за 7 дней ≥ $467M в сутки. Вход — открытие 4h-свечи 04:00 UTC (06:00 / 07:00 Киев).
Сетка (шорт, 4h-свечи, если в свече стоп и тейк — стоп, комиссия 0,1%, фандинг не учтён):
  стоп 10 / 15 / 20 / 30 × тейк 10 / 15 / 20 / 30 × держать до 3 / 5 / 7 / 10 / 14 / 21 / 30 дней.
Сохраняются все сделки с моментом выхода — для симуляции депозита.
"""

import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-11-01"
import history as Hst  # noqa: E402
import pump_life as PL  # noqa: E402
import datetime as dt
from zoneinfo import ZoneInfo
KYIV = ZoneInfo("Europe/Kyiv")

DIR = "results/fade_big7"
SRC = "results/vol_fade/fade_trades.csv.gz"
H = 3600 * 1000
FEE = 0.1
STOPS, TAKES, DAYS = (10, 15, 20, 30), (10, 15, 20, 30), (3, 5, 7, 10, 14, 21, 30)
TURN = 467


def main():
    ev = pd.read_csv(SRC)
    ev = ev[(ev["событие"] == "угасание ≤33%") & (ev["оборот 7д $M"] > TURN)][["symbol", "t"]]
    rows = []
    for sym, g in ev.groupby("symbol"):
        d0 = dt.datetime.fromtimestamp(int(g.t.min()) / 1000, dt.timezone.utc).date()
        d1 = dt.datetime.fromtimestamp(int(g.t.max()) / 1000, dt.timezone.utc).date() + dt.timedelta(days=32)
        try:
            k = PL.klines_any("um", sym, d0, d1)
        except Exception as e:  # noqa: BLE001
            print(sym, "ошибка", repr(e), flush=True)
            continue
        if k is None or not len(k):
            continue
        k = k.sort_values("open_time").drop_duplicates("open_time")
        t = k.open_time.to_numpy().astype(np.int64)
        o, h, l, c = (k[x].to_numpy(float) for x in ("open", "high", "low", "close"))
        for te4 in g.t:
            day = dt.datetime.fromtimestamp(int(te4) / 1000, dt.timezone.utc).date()
            te = int(dt.datetime(day.year, day.month, day.day, 7, tzinfo=KYIV).timestamp() * 1000)
            i = int(np.searchsorted(t, te))
            N = 30 * 24
            if i >= len(t) or t[i] != te or i + N > len(t):
                continue
            e = o[i]
            r = {"symbol": sym, "t": int(te)}
            up, dn = h[i:i + N] / e * 100 - 100, 100 - l[i:i + N] / e * 100
            for st in STOPS:
                hs = np.flatnonzero(up >= st)
                for tk in TAKES:
                    ht = np.flatnonzero(dn >= tk)
                    for d in DAYS:
                        m = d * 24
                        si = hs[hs < m][0] if (hs < m).any() else 10**9
                        ti = ht[ht < m][0] if (ht < m).any() else 10**9
                        if si <= ti and si < 10**9:
                            v, j = -st, i + si
                        elif ti < 10**9:
                            v, j = tk, i + ti
                        else:
                            v, j = (1 - c[i + m - 1] / e) * 100, i + m - 1
                        r[f"{st}/{tk}/{d}"] = round(v - FEE, 3)
                        r[f"выход {st}/{tk}/{d}"] = int(t[j]) + H
            rows.append(r)
        print(sym, len(rows), flush=True)
    d = pd.DataFrame(rows)
    d["год"] = pd.to_datetime(d.t, unit="ms").dt.year
    os.makedirs(DIR, exist_ok=True)
    d.to_csv(f"{DIR}/fade_big7_trades.csv.gz", index=False)
    out = ["# Шорт на угасании пампа, крупные монеты (оборот ≥ $467M в сутки), вход в 07:00 по Киеву: стоп / тейк / срок", "",
           f"Сделок: {len(d)}. В ячейке — средний % цены на сделку с комиссией (доля в плюсе). Худший год — по среднему.", ""]
    rows = []
    for st in STOPS:
        for tk in TAKES:
            for dd in DAYS:
                col = f"{st}/{tk}/{dd}"
                yr = {y: d[d["год"] == y][col].mean() for y in sorted(d["год"].unique())}
                rows.append({"стоп": st, "тейк": tk, "дней": dd, "все": d[col].mean(), "в плюсе": (d[col] > 0).mean() * 100,
                             "держим дн. (сред.)": ((d[f"выход {col}"] - d.t) / (24 * H)).mean(),
                             "худший год": min(yr.values()), **{str(y): v for y, v in yr.items()}})
    t_ = pd.DataFrame(rows)
    fmt = lambda v: f"{v:+.2f}%"  # noqa: E731
    def show(x):
        x = x.copy()
        for c_ in x.columns:
            if c_ in ("все", "худший год") or c_.isdigit():
                x[c_] = x[c_].map(fmt)
        x["в плюсе"] = x["в плюсе"].map(lambda v: f"{v:.0f}%")
        x["держим дн. (сред.)"] = x["держим дн. (сред.)"].map(lambda v: f"{v:.1f}")
        return x.to_markdown(index=False)
    for dd in DAYS:
        x = t_[t_["дней"] == dd].sort_values("худший год", ascending=False).head(5)
        out += [f"## До {dd} дней: лучшие 5 по худшему году", "", show(x), ""]
    out += ["## Все варианты со стопом 10 и 15", "", show(t_[t_["стоп"] <= 15].sort_values(["стоп", "тейк", "дней"])), ""]
    open(f"{DIR}/fade_big7_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    main()
