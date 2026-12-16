"""Детектор старта пампа по 5-минутке (идея 16.12.2026, пример CLO: свеча 13:40 — объём ×76 нормы, OI +5% за 5 мин,
покупки 63%, ликвидаций ещё нет; на её закрытии цена +3,4% от старта, дальше ещё +75%).

ДАННЫЕ: 5-минутные свечи фьючерсов Binance (архив), 2025-01 … 2026-12; OI раз в 5 минут — архив metrics (только для
  дней с кандидатами). Все USDT-перпетуалы без акций/сырья.
КАНДИДАТ (свеча i): объём свечи ≥ ×15 медианной 5-минутки за 7 дней; объём ≥ $50k; свеча зелёная, рост за свечу ≥ 2%;
  монета до этого спокойна: изменение за 24 ч до свечи от −10% до +10%. У монеты не чаще раза в сутки.
ПРИЗНАКИ: × объёма (15 / 20 / 50 / 100+), рост свечи (2–5 / 5–10 / 10%+), доля покупок по рынку, изменение OI за свечу
  (+3 / +5 / +10%) и он же в разах к обычному: |изменение OI за 5 мин| против медианы за 7 дней (×10 / ×30 / ×50).
ИСХОД: вход по открытию следующей 5-минутки (на практике — секунды после закрытия сигнальной). Максимум за 1 / 4 / 24 ч.
СДЕЛКИ: лонг, стоп 5 / 10%, тейк 10 / 20 / 30%, держать до 1 / 4 / 24 ч; затраты 0,3% (комиссия 0,1 + проскальзывание
  0,2 — в начале пампа книга тонкая). Стоп и тейк в одной свече — стоп.
MODE=shard / combine.
"""
import glob
import os

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2024-12-20")
import history as Hst  # noqa: E402
import pump_life as PL  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/pump_start"
FROM = pd.Timestamp("2025-01-01").value // 10**6
M5 = 300_000
COST = 0.3
VARS = [(st, tk, hold) for hold in (144, 288, 1152, 1440) for st in (5, 8, 10) for tk in (20, 30, 50)]
QUIET = os.environ.get("QUIET", "1") == "1"   # 16.12: «тихая» свеча — ход от −3 до +3% при огромном объёме (TRUST 08.12 04:10)   # 16.12 v4: до 5 дней
HN = {12: "1ч", 48: "4ч", 144: "12ч", 288: "24ч", 1152: "4д", 1440: "5д"}


def trade(o, h, l, c, i, st, tk, hold, cost=0.0):
    e = o[i + 1]
    j1 = min(i + 1 + hold, len(o) - 1)
    hi, lo = h[i + 1:j1], l[i + 1:j1]
    s = np.nonzero(lo <= e * (1 - st / 100))[0]
    t = np.nonzero(hi >= e * (1 + tk / 100))[0]
    s0 = s[0] if len(s) else 10**9
    t0 = t[0] if len(t) else 10**9
    if s0 == t0 == 10**9:
        return (o[j1] / e - 1) * 100 - cost
    return -st - cost if s0 <= t0 else tk - cost


def analyse(sym, k):
    o, h, l, c = (k[x].values for x in ("open", "high", "low", "close"))
    qv, tb, t = k.quote_volume.values, k.taker_buy_quote_volume.values, k.open_time.values
    med = pd.Series(qv).rolling(2016, min_periods=1000).median().shift(1).values
    x = qv / np.where(med > 0, med, np.nan)
    ret = (c / o - 1) * 100
    ch24 = (o / np.roll(c, 288) - 1) * 100
    ch2h = (o / np.roll(c, 24) - 1) * 100
    ch30 = (o / np.roll(c, 8640) - 1) * 100
    rng = (pd.Series(h).rolling(288).max() / pd.Series(l).rolling(288).min() - 1).values * 100
    cand = np.nonzero((t >= FROM) & (x >= 15) & (qv >= 50_000) & (np.abs(ret) <= 3 if QUIET else ret >= 2) & (np.abs(ch24) <= 10))[0]
    rows, last = [], -10**9
    for i in cand:
        if i < 8700 or i >= len(o) - 1445 or i - last < 288:
            continue
        last = i
        e = o[i + 1]
        r = {"symbol": sym, "t": int(t[i]), "×": round(x[i], 1), "рост свечи %": round(ret[i], 2), "объём $": round(qv[i]),
             "покупки %": round(tb[i] / qv[i] * 100, 1), "за 24ч до %": round(ch24[i], 2),
             "за 2ч до %": round(ch2h[i], 2), "за 30д до %": round(ch30[i], 1),
             "размах дня 30д %": round(float(np.nanmean(rng[i - 30 * 288:i:288])), 2)}
        for hold, nm in HN.items():
            if i + 1 + hold >= len(o):
                continue
            r[f"макс {nm} %"] = round((h[i + 1:i + 1 + hold].max() / e - 1) * 100, 1)
        for st, tk, hold in VARS:
            g = trade(o, h, l, c, i, st, tk, hold)       # без затрат; затраты вычитаем при сводке
            r[f"с{st} т{tk} {HN[hold]}"] = round(g, 3)
        rows.append(r)
    if rows and not QUIET:   # OI за сигнальную свечу (в «тихом» прогоне не берём — слишком много кандидатов) — из metrics только за нужные дни
        days = sorted({(pd.to_datetime(r["t"], unit="ms") - pd.Timedelta(days=k)).date() for r in rows for k in range(8)})
        try:
            met = PL.metrics(sym, days)
        except Exception:  # noqa: BLE001
            met = None
        for r in rows:
            r["OI изм %"] = np.nan
            r["OI ×обычного"] = np.nan
            if met is None:
                continue
            a = met[(met.t >= r["t"] - M5) & (met.t <= r["t"])]
            b = met[(met.t >= r["t"] + M5 - 60_000) & (met.t <= r["t"] + M5 + 60_000)]
            if len(a) and len(b) and a.oi_usd.iloc[-1] > 0:
                r["OI изм %"] = round((b.oi_usd.iloc[0] / a.oi_usd.iloc[-1] - 1) * 100, 2)
                hist = met[(met.t >= r["t"] - 7 * 288 * M5) & (met.t < r["t"] - M5)].oi_usd
                typ = (hist.pct_change().abs() * 100).median() if len(hist) > 500 else np.nan
                r["OI ×обычного"] = round(abs(r["OI изм %"]) / typ, 1) if typ and typ > 0 else np.nan
    return rows


def shard():
    k_, n = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI][k_::n]
    rows = []
    for m, s in enumerate(syms):
        try:
            k = Hst.load_klines(s, "5m")
            if k is not None and len(k) > 3000:
                rows += analyse(s, k.reset_index(drop=True))
        except Exception as e:  # noqa: BLE001
            print(s, e)
        if m % 10 == 0:
            print(m, len(syms), len(rows), flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def stat(x):
    x = x.dropna()
    return f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"


def combine():
    d = pd.concat([pd.read_csv(f) for f in glob.glob(f"{DIR}/parts/*.csv.gz")], ignore_index=True)
    d["пг"] = pd.to_datetime(d.t, unit="ms").dt.year.astype(str) + "-" + np.where(pd.to_datetime(d.t, unit="ms").dt.month <= 6, "1", "2")
    # ликвидации за 60 дней (Coinalyze, дневные) — сохранены в results/pre_liq/raw
    lq = pd.read_csv("results/pre_liq/raw/liq_daily.csv.gz")
    lq["tot"] = lq.ll + lq.ls
    mx = {}
    for s_, q in lq.groupby("symbol"):
        q = q.set_index("t").tot.sort_index()
        mx[s_] = q.rolling(60, min_periods=30).max().shift(1)
    d["ликв 60д макс $"] = [mx[s_].get((t // 1000) // 86400 * 86400, np.nan) if s_ in mx else np.nan for s_, t in zip(d.symbol, d.t)]
    d.to_csv(f"{DIR}/pump_start_all.csv.gz", index=False)
    if "OI изм %" not in d:
        d["OI изм %"] = np.nan
    clo = (d["×"] >= 50) & (d["OI изм %"] >= 5)
    nottop = d["за 2ч до %"] < 3
    flat = (d["за 30д до %"].abs() <= 15) & (d["размах дня 30д %"] < 6)
    quiet = d["ликв 60д макс $"] < 250_000
    if QUIET:
        groups = [("все тихие свечи, объём ×15+", d.index == d.index), ("×30+", d["×"] >= 30), ("×50+", d["×"] >= 50),
                  ("×100+", d["×"] >= 100), ("×50+ и свеча зелёная (0…+3%)", (d["×"] >= 50) & (d["рост свечи %"] >= 0)),
                  ("×50+ и свеча красная (−3…0%)", (d["×"] >= 50) & (d["рост свечи %"] < 0)),
                  ("×50+ и покупки ≥ 55%", (d["×"] >= 50) & (d["покупки %"] >= 55)),
                  ("×50+ + не на вершине", (d["×"] >= 50) & nottop), ("×50+ + не на вершине + тихие ликв.", (d["×"] >= 50) & nottop & quiet),
                  ("×50+ + боковик", (d["×"] >= 50) & flat)]
    else:
      groups = [("все (×15+)", d.index == d.index), ("не на вершине (2ч < +3%)", nottop), ("боковик 30д", flat),
              ("как CLO", clo), ("как CLO + не на вершине", clo & nottop), ("как CLO + боковик", clo & flat),
              ("как CLO + не на вершине + боковик", clo & nottop & flat),
              ("как CLO + не на вершине + боковик + тихие ликв.", clo & nottop & flat & quiet),
              ("×15+ + не на вершине + боковик", nottop & flat), ("×15+ + не на вершине + боковик + тихие", nottop & flat & quiet),
              ("OI ≥ +10% + не на вершине + боковик", (d["OI изм %"] >= 10) & nottop & flat)]
    md = [__doc__, "\n16.12 v4: добавлены условия «не на вершине» (за 2 ч до сигнала рост < 3%), «боковик» (за 30 дней ±15% и средний "
          "размах дня < 6%), «тихие ликвидации» (за 60 дней ни дня ≥ $250k); срок до 5 дней, стопы 5/8/10%, тейки 20/30/50%.\n",
          f"Кандидатов: {len(d)}, монет {d.symbol.nunique()}\n"]
    tab = []
    for nm, m in groups:
        g = d[m]
        tab.append({"группа": nm, "сигналов": len(g), "≥+20% за 12ч": f"{(g['макс 12ч %'] >= 20).mean():.0%}",
                    "памп ≥+20% за 24ч": f"{(g['макс 24ч %'] >= 20).mean():.0%}",
                    "≥+20% за 5 дн": f"{(g['макс 5д %'] >= 20).mean():.0%}", "≥+50% за 5 дн": f"{(g['макс 5д %'] >= 50).mean():.0%}",
                    "медиана макс 5 дн": f"{g['макс 5д %'].median():.1f}%"})
    md.append("## 1. Как часто настоящий памп\n")
    md.append(pd.DataFrame(tab).to_markdown(index=False))
    cols = [f"с{st} т{tk} {HN[hold]}" for st, tk, hold in VARS]
    md.append("\n## 2. Сделки (лонг, затраты 0,3%): 4 лучших варианта в каждой группе, по полугодиям\n")
    for nm, m in groups:
        g = d[m]
        if len(g) < 30:
            continue
        best = sorted(cols, key=lambda c: -(g[c] - COST).mean())[:4]
        rows = []
        for c in best:
            x = g[c] - COST
            row = {"вариант": c, "все": f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%})"}
            for p, gp in g.groupby("пг"):
                row[p] = f"{(gp[c] - COST).mean():+.2f} ({len(gp)})"
            rows.append(row)
        md.append(f"\n### {nm} ({len(g)})\n")
        md.append(pd.DataFrame(rows).to_markdown(index=False))
    open(f"{DIR}/pump_start_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:9000])


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
