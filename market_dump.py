"""
Массовые проливы альтов: какие показатели рынка были перед ними (2022–2026) и что они показывали в ноябре 2026.

Каждый день (UTC) по всем фьючерсам Binance (без акций, BTCDOM, USDC):
  цена и оборот — дневные свечи; фандинг — средний за день (% за 8 ч);
  по 40 самым ликвидным монетам + BTC — OI, толпа (L/S всех аккаунтов) и топ-трейдеры на 00:00 UTC.
Рыночные показатели дня (известны к концу дня):
  альты за 1 / 3 / 7 дней — медиана по альтам с оборотом ≥ $2M; ширина — доля альтов выше средней 50 дней;
  BTC за 1 / 7 / 30 дней и к средней 50 дней; альты против BTC за 7 дней;
  фандинг — медиана по монетам, доля монет с отрицательным фандингом;
  OI ликвидных монет за 1 / 3 / 7 дней; толпа и топы — медианы по ликвидным монетам и их изменение за 7 дней;
  оборот альтов 7 дней к 30 дням.
ПРОЛИВ — медиана альтов за следующие 3 дня ≤ −8% (берётся первый день, следующий — не раньше чем через 7 дней).
Вывод: (1) как часто пролив начинался в ближайшие 3 дня при разных значениях показателей (5 групп),
(2) средние показатели за 1 / 3 / 7 дней до проливов против обычных дней, (3) таблица по дням ноября 2026.
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import datetime as dt
import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-09-01"
import history as Hst  # noqa: E402
import pump_funding as PF  # noqa: E402
import pump_life as PL  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/market_dump"
D = 24 * 3600 * 1000
FROM = dt.date(2022, 1, 1)
TOP = """BTC ETH SOL XRP DOGE BNB ADA AVAX LINK DOT LTC BCH TRX NEAR APT ARB OP SUI FIL ATOM ETC UNI AAVE INJ TIA SEI
WLD 1000PEPE WIF ORDI TON ENA JUP FET RENDER MATIC POL HBAR ICP STX""".split()
TOP = {s + "USDT" for s in TOP}
DROP, DROP_D = -8.0, 3


def coin(sym):
    k = Hst.load_klines(sym, "1d")
    if k is None or len(k) < 60:
        return None
    k["day"] = pd.to_datetime(k.open_time, unit="ms").dt.date
    out = k[["day", "close", "quote_volume"]].copy()
    out["symbol"] = sym
    try:
        f = PF.funding_full(sym)
    except Exception:  # noqa: BLE001
        f = None
    if f is not None and len(f):
        f = f.assign(day=pd.to_datetime(f.t, unit="ms").dt.date)
        fm = f.groupby("day").rate8.mean()
        out["funding"] = out.day.map(fm)
    if sym in TOP:
        days = [d for d in out.day if d >= FROM]
        met = PL.metrics(sym, set(days))
        if met is not None and len(met):
            met["day"] = pd.to_datetime(met.t, unit="ms").dt.date
            first = met.sort_values("t").groupby("day").first()   # ~00:05 UTC
            for col in ("oi_usd", "glob", "top_pos"):
                out[col] = out.day.map(first[col])
    return out


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(("BTCDOM", "USDC"))][k_::n_]
    parts = []
    for n, s in enumerate(syms):
        try:
            x = coin(s)
            if x is not None:
                parts.append(x)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 20 == 0:
            print(f"{n}/{len(syms)} {s}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    (pd.concat(parts) if parts else pd.DataFrame()).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def market(d):
    d = d.sort_values(["symbol", "day"]).copy()
    g = d.groupby("symbol")
    d["r1"] = g.close.pct_change() * 100
    d["r3"] = g.close.pct_change(3) * 100
    d["r7"] = g.close.pct_change(7) * 100
    d["ma50"] = g.close.transform(lambda s: s.rolling(50, min_periods=50).mean())
    d["fwd3"] = (g.close.shift(-DROP_D) / d.close - 1) * 100
    d["v7"] = g.quote_volume.transform(lambda s: s.rolling(7).mean())
    d["v30"] = g.quote_volume.transform(lambda s: s.shift(7).rolling(30).mean())
    d["oi1"] = g.oi_usd.pct_change() * 100 if "oi_usd" in d else np.nan
    for c, n in (("oi3", 3), ("oi7", 7)):
        d[c] = g.oi_usd.pct_change(n) * 100
    d["glob7"] = g.glob.diff(7)
    d["top7"] = g.top_pos.diff(7)
    btc = d[d.symbol == "BTCUSDT"].set_index("day")
    alt = d[(d.symbol != "BTCUSDT") & (d.v7 >= 2e6)]
    m = pd.DataFrame(index=sorted(alt.day.unique()))
    ag = alt.groupby("day")
    m["альты 1д %"] = ag.r1.median()
    m["альты 3д %"] = ag.r3.median()
    m["альты 7д %"] = ag.r7.median()
    m["выше MA50 %"] = ag.apply(lambda x: (x.close > x.ma50).sum() / x.ma50.notna().sum() * 100 if x.ma50.notna().sum() else np.nan)
    m["вперёд 3д %"] = ag.fwd3.median()
    m["фандинг мед. %"] = ag.funding.median()
    m["фандинг < 0, доля %"] = ag.funding.apply(lambda s: (s < 0).mean() * 100 if s.notna().any() else np.nan)
    m["оборот 7д/30д"] = ag.v7.sum() / ag.v30.sum()
    m["BTC 1д %"] = btc.r1
    m["BTC 7д %"] = btc.r7
    m["BTC 30д %"] = btc.close.pct_change(30) * 100
    m["BTC к MA50 %"] = (btc.close / btc.ma50 - 1) * 100
    m["альты − BTC 7д"] = m["альты 7д %"] - m["BTC 7д %"]
    top = d[d.symbol.isin(TOP) & (d.symbol != "BTCUSDT")]
    tg = top.groupby("day")
    oi = tg.oi_usd.sum(min_count=10)
    m["OI ликвидных 1д %"] = oi.pct_change() * 100
    m["OI ликвидных 3д %"] = oi.pct_change(3) * 100
    m["OI ликвидных 7д %"] = oi.pct_change(7) * 100
    m["толпа L/S"] = tg.glob.median()
    m["толпа 7д изм."] = tg.glob7.median()
    m["топы L/S"] = tg.top_pos.median()
    m["топы 7д изм."] = tg.top7.median()
    m["BTC толпа L/S"] = btc.glob
    m["BTC OI 7д %"] = btc.oi7
    return m


FEATS = ["альты 1д %", "альты 3д %", "альты 7д %", "выше MA50 %", "фандинг мед. %", "фандинг < 0, доля %", "оборот 7д/30д",
         "BTC 1д %", "BTC 7д %", "BTC 30д %", "BTC к MA50 %", "альты − BTC 7д", "OI ликвидных 1д %", "OI ликвидных 3д %",
         "OI ликвидных 7д %", "толпа L/S", "толпа 7д изм.", "топы L/S", "топы 7д изм.", "BTC толпа L/S", "BTC OI 7д %"]


def combine():
    d = pd.concat([pd.read_csv(p) for p in glob.glob(f"{DIR}/parts/*.csv.gz") if os.path.getsize(p) > 30], ignore_index=True)
    d["day"] = pd.to_datetime(d.day).dt.date
    for c in ("funding", "oi_usd", "glob", "top_pos"):
        if c not in d:
            d[c] = np.nan
    m = market(d)
    m = m[m.index >= FROM].replace([np.inf, -np.inf], np.nan)
    m.index = pd.to_datetime(m.index)
    # проливы
    ev, last = [], None
    for day, v in m["вперёд 3д %"].items():
        if v <= DROP and (last is None or (day - last).days >= 7):
            ev.append(day)
            last = day
    m["пролив через ≤3 дн."] = False
    for e in ev:
        m.loc[(m.index >= e - pd.Timedelta(days=3)) & (m.index < e), "пролив через ≤3 дн."] = True
    m["день пролива"] = m.index.isin(ev)
    m.to_csv(f"{DIR}/market_daily.csv.gz")
    m["период"] = np.where(m.index.year <= 2024, "2022–24", "2025–26")
    base = m.groupby("период")["пролив через ≤3 дн."].mean() * 100
    out = ["# Массовые проливы альтов: что было перед ними", "",
           f"Пролив — медиана альтов за 3 дня ≤ {DROP:g}%. Найдено {len(ev)} проливов с 2022 года.", "",
           "Даты проливов (первый день, Киевская дата = дата UTC): " + ", ".join(e.strftime("%d.%m.%Y") for e in ev), "",
           f"Обычная доля дней «пролив в ближайшие 3 дня»: 2022–24 — {base.get('2022–24', np.nan):.1f}%, 2025–26 — {base.get('2025–26', np.nan):.1f}%.", ""]
    # 2) до проливов против обычных
    rows = []
    for f in FEATS:
        r = {"показатель": f, "обычный день": f"{m[f].median():.3g}"}
        for k in (1, 3, 7):
            vals = [m[f].get(e - pd.Timedelta(days=k), np.nan) for e in ev]
            r[f"за {k} дн. до"] = f"{np.nanmedian(vals):.3g}" if np.isfinite(vals).any() else "—"
        r["в день пролива"] = f"{np.nanmedian([m[f].get(e, np.nan) for e in ev]):.3g}"
        rows.append(r)
    out += ["## Медианы показателей перед проливами против обычного дня", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # 1) вероятность по группам
    out += ["## Как часто пролив начинался в ближайшие 3 дня — по группам показателя (границы по всей истории)", ""]
    for f in FEATS:
        x = m[f].dropna()
        if x.nunique() < 5:
            continue
        try:
            b = pd.qcut(m[f], 5, duplicates="drop")
        except ValueError as e:
            out += [f"### {f}", "", f"(не удалось разбить на группы: {e})", ""]
            continue
        rows = []
        for iv in b.cat.categories:
            r = {f: f"{iv.left:.3g} … {iv.right:.3g}"}
            for p in ("2022–24", "2025–26"):
                g = m[(b == iv) & (m["период"] == p)]
                r[f"дней {p}"] = len(g)
                r[f"пролив {p}"] = f"{g['пролив через ≤3 дн.'].mean() * 100:.0f}%" if len(g) else "—"
            rows.append(r)
        out += [f"### {f}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # 3) ноябрь 2026
    nov = m[m.index >= pd.Timestamp("2026-10-25")].copy()
    show = ["альты 1д %", "альты 7д %", "выше MA50 %", "BTC 1д %", "BTC к MA50 %", "фандинг мед. %", "фандинг < 0, доля %",
            "OI ликвидных 3д %", "толпа L/S", "топы L/S", "оборот 7д/30д", "день пролива"]
    nv = nov[show].copy()
    nv.index = nv.index.strftime("%d.%m")
    out += ["## По дням с 25.10.2026", "", nv.round(3).to_markdown(), ""]
    open(f"{DIR}/market_dump_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
