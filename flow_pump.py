"""«Отток сокращается» перед пампом (идея Анастасии 16.12.2026, пример CLO: Coinglass «чистый приток» фьючерсов
за 3 дня −$198.6k, но +82% к прошлым 3 дням — отток резко уменьшился, а потом памп +98%).

ЧИСТЫЙ ПРИТОК (как у Coinglass) = покупки по рынку − продажи по рынку, $ (из дневных свечей фьючерса Binance:
  2 × taker_buy_quote_volume − quote_volume). Все USDT-перпетуалы (без акций), 2025–2026.
ПРИЗНАКИ к закрытию дня d:
  F3 — приток за 3 дня (d−2..d), F3п — за 3 дня до них; F7, F30 — за 7 и 30 дней.
  А) «отток сокращается»: F3 < 0, F3п < 0 и |F3| меньше |F3п| хотя бы на 50% (у CLO — на 82%).
  Б) то же + долгий отток (F7 < 0 и F30 < 0) — как у CLO.
  В) «разворот»: F3 > 0 после F3п < 0 и F30 < 0.
ПАМП: день, когда максимум ≥ +30% к закрытию предыдущего дня.
ВОПРОСЫ: 1) как часто признак был перед пампом (за 1–3 дня) против обычного дня;
  2) после дня с признаком — как часто памп в ближайшие 3 дня против обычной частоты;
  3) сделка: лонг с открытия d+1, 3 и 7 дней, стоп 15%, с комиссией 0,1%.
MODE=shard / combine.
"""
import glob
import os

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2024-11-01")
import history as Hst  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/flow_pump"
FROM = pd.Timestamp("2025-01-01").value // 10**6
FEE = 0.1


def long_trade(o, h, l, i, hold, stop=15):
    e = o[i + 1]
    for j in range(i + 1, min(i + 1 + hold, len(o))):
        if l[j] <= e * (1 - stop / 100):
            return -stop - FEE
    j = min(i + 1 + hold, len(o) - 1)
    return (o[j] / e - 1) * 100 - FEE


def analyse(sym, k):
    o, h, l, c = (k[x].values for x in ("open", "high", "low", "close"))
    qv, tb = k.quote_volume.values, k.taker_buy_quote_volume.values
    t = k.open_time.values
    flow = pd.Series(2 * tb - qv)
    F3, F7, F30 = flow.rolling(3).sum().values, flow.rolling(7).sum().values, flow.rolling(30).sum().values
    F3p = np.roll(F3, 3)
    pump = np.r_[False, h[1:] >= c[:-1] * 1.30]
    rows = []
    for i in range(35, len(o) - 8):
        if t[i] < FROM or qv[i] < 1_000_000:
            continue
        A = F3[i] < 0 and F3p[i] < 0 and abs(F3[i]) <= 0.5 * abs(F3p[i])
        B = A and F7[i] < 0 and F30[i] < 0
        V = F3[i] > 0 and F3p[i] < 0 and F30[i] < 0
        rows.append({"symbol": sym, "t": int(t[i]), "A": int(A), "B": int(B), "V": int(V),
                     "улучшение %": round((1 - abs(F3[i]) / abs(F3p[i])) * 100, 1) if F3p[i] < 0 and F3[i] < 0 else np.nan,
                     "памп через 1–3 дн": int(pump[i + 1:i + 4].any()),
                     "памп сегодня": int(pump[i]),
                     "лонг 3д": round(long_trade(o, h, l, i, 3), 2), "лонг 7д": round(long_trade(o, h, l, i, 7), 2)})
    return rows


def shard():
    k_, n = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI][k_::n]
    rows = []
    for m, s in enumerate(syms):
        try:
            k = Hst.load_klines(s, "1d")
            if k is not None and len(k) > 45:
                rows += analyse(s, k.reset_index(drop=True))
        except Exception as e:  # noqa: BLE001
            print(s, e)
        if m % 20 == 0:
            print(m, len(syms), len(rows), flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def combine():
    d = pd.concat([pd.read_csv(f) for f in glob.glob(f"{DIR}/parts/*.csv.gz")], ignore_index=True)
    d["год"] = pd.to_datetime(d.t, unit="ms").dt.year
    d = d.sort_values(["symbol", "t"])
    # «был ли признак за 1–3 дня до пампа»: смотрим признак в днях d−1..d−3 относительно дня пампа
    for f in ("A", "B", "V"):
        d[f"{f} за 1–3 дн до"] = d.groupby("symbol")[f].transform(lambda x: x.shift(1).rolling(3).max())
    base_rate = d["памп через 1–3 дн"].mean()
    md = [__doc__, f"\nДней (монета × день): {len(d)}; дней-пампов: {int(d['памп сегодня'].sum())}; "
                   f"обычная частота «памп в ближайшие 3 дня»: {base_rate:.2%}\n"]
    md.append("## 1. Был ли признак за 1–3 дня до пампа — против обычного дня\n")
    tab = []
    P = d[d["памп сегодня"] == 1]
    for f, nm in (("A", "А: отток сократился ≥50%"), ("B", "Б: + долгий отток (как CLO)"), ("V", "В: разворот в приток")):
        tab.append({"признак": nm, "перед пампом": f"{P[f + ' за 1–3 дн до'].mean():.0%}",
                    "обычный день": f"{d[f + ' за 1–3 дн до'].mean():.0%}"})
    md.append(pd.DataFrame(tab).to_markdown(index=False))
    md.append("\n## 2. После дня с признаком: памп в ближайшие 3 дня и лонг (стоп 15%, с комиссией)\n")
    tab = []
    for nm, m in (("все дни", d.index == d.index), ("А", d.A == 1), ("Б (как CLO)", d.B == 1),
                  ("Б и улучшение ≥ 80%", (d.B == 1) & (d["улучшение %"] >= 80)), ("В", d.V == 1)):
        g = d[m]
        for y, gy in [("все", g)] + list(g.groupby("год")):
            tab.append({"признак": nm, "год": y, "дней": len(gy), "памп за 3 дня": f"{gy['памп через 1–3 дн'].mean():.2%}",
                        "лонг 3д": f"{gy['лонг 3д'].mean():+.2f} ({(gy['лонг 3д'] > 0).mean():.0%})",
                        "лонг 7д": f"{gy['лонг 7д'].mean():+.2f} ({(gy['лонг 7д'] > 0).mean():.0%})"})
    md.append(pd.DataFrame(tab).to_markdown(index=False))
    open(f"{DIR}/flow_pump_summary.md", "w").write("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
