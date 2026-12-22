"""Сильные дневные движения 2026 (±20%) и новости: были ли, какие, как повлияли (идея 19.12.2026).

ДВИЖЕНИЯ: дневные свечи (UTC) всех USDT-фьючерсов Binance (без акций), 2026 год: закрытие дня к закрытию прошлого
  ≥ +20% или ≤ −20%. Одна монета — одно событие в 3 дня.
ОТКУДА НОВОСТИ (±1 день от дня движения):
  1) лента объявлений Binance (листинги/фьючерсы/делистинги/«последние новости») — монета в заголовке;
  2) старт торгов монетой на Upbit / Bithumb / Coinbase (results/upbit_listing, results/cex_listing);
  3) мировые новости GDELT (открытая база) по тикеру + crypto/token — для топ-250 монет, до 350 запросов;
  4) «весь рынок»: BTC за день ±5% или ≥ 30% монет в ту же сторону ≥ 5% — общая новость, не про монету.
  Остальное — «новости не нашли» (в т.ч. новости в соцсетях/у проектов, которых нет в этих источниках).
ЧТО ДАЛЬШЕ: ход за 1 / 3 / 7 дней после дня движения (от закрытия) — продолжение или откат, по типам новостей.
Живых ботов не трогает.
"""
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests

YR = int(os.environ.get("NEWS_YEAR", 2026))
os.environ.setdefault("START", f"{YR - 1}-12-01")
import datetime as dt  # noqa: E402

import history as Hst  # noqa: E402
import round_break as RB  # noqa: E402
import tradfi  # noqa: E402

RB.START = dt.date(YR - 1, 12, 1)
OUT = "results/news_moves" if YR == 2026 else f"results/news_{YR}"
D = 86_400_000
COMMON = {"APR", "USD", "ETF", "NEW", "ALL", "TOP", "VIP", "NFT", "AI", "ON", "RE", "OK", "FOR", "THE", "AND", "PUMP",
          "LINK", "MOVE", "SAFE", "TRUMP", "WAL", "EARN", "LOAN", "ALPHA", "SEED", "SPOT", "MARGIN", "FUTURES", "POOL"}
CAT = {48: "Binance: листинг/запуск", 49: "Binance: новости", 161: "Binance: делистинг"}


def base(sym):
    b = sym[:-4]
    for p in ("1000000", "10000", "1000"):
        if b.startswith(p) and len(b) > len(p):
            return b[len(p):]
    return b


def daily(sym):
    try:
        k = RB.klines(sym, "1d")
    except Exception:  # noqa: BLE001
        return sym, None
    return sym, k


def coindesk(sym_base, t_ms):
    """Новости из GDELT (открытая база мировых новостей): тикер + crypto/token, ±1 день."""
    a = pd.to_datetime(t_ms - D, unit="ms").strftime("%Y%m%d%H%M%S")
    b = pd.to_datetime(t_ms + 2 * D, unit="ms").strftime("%Y%m%d%H%M%S")
    try:
        r = requests.get("https://api.gdeltproject.org/api/v2/doc/doc",
                         params={"query": f'"{sym_base}" (crypto OR token OR coin OR binance)', "mode": "artlist",
                                 "format": "json", "maxrecords": 20, "startdatetime": a, "enddatetime": b},
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        if r.status_code != 200:
            return None
        j = r.json() if r.text.strip().startswith("{") else {}
        return [x.get("title", "") for x in j.get("articles", [])]
    except Exception:  # noqa: BLE001
        return None


def main():
    os.makedirs(OUT, exist_ok=True)
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and s != "BTCDOMUSDT"]
    with ThreadPoolExecutor(8) as ex:
        data = dict(ex.map(daily, syms))
    closes = {}
    for s, k in data.items():
        if k is not None and len(k) > 10:
            closes[s] = k.set_index("open_time").close
    C = pd.DataFrame(closes).sort_index()
    R = C.pct_change() * 100
    y0 = int(pd.Timestamp(f"{YR}-01-01", tz="UTC").timestamp() * 1000)
    med = R.median(axis=1)
    btc = R.get("BTCUSDT")
    ann = pd.read_csv("results/monitoring_tag/announcements.csv.gz")
    ann = ann[ann.t >= y0 - 3 * D]
    starts = []
    for f, name in (("results/upbit_listing/upbit_starts.csv", "Upbit"), ("results/cex_listing/bithumb_starts.csv", "Bithumb"),
                    ("results/cex_listing/coinbase_starts.csv", "Coinbase")):
        try:
            x = pd.read_csv(f)
            starts += [(m, int(t), name) for m, t in zip(x["монета"], x["T"])]
        except OSError:
            pass
    ev = []
    for s in C.columns:
        r = R[s]
        last = -10**15
        for t, v in r[(r.index >= y0) & (r.index < int(pd.Timestamp(f"{YR + 1}-01-01", tz="UTC").timestamp() * 1000))].items():
            if not np.isfinite(v) or abs(v) < 20 or t - last < 3 * D:
                continue
            last = t
            ev.append((s, int(t), float(v)))
    print("событий:", len(ev), flush=True)
    rows, cd_ok, cd_calls, cd_good = [], YR == 2026, 0, 0
    liq = {s: float(data[s].set_index("open_time").quote_volume.loc[:y0].tail(30).sum()) if data.get(s) is not None else 0
           for s in C.columns}
    toprank = {s: i for i, s in enumerate(sorted(liq, key=liq.get, reverse=True))}
    for s, t, v in sorted(ev, key=lambda e: e[1]):
        b = base(s)
        if len(b) <= 3 or b in COMMON:
            pat = re.compile(rf"\({re.escape(b)}\)|\b{re.escape(b)}USDT\b")
        else:
            pat = re.compile(rf"(?<![A-Za-z0-9]){re.escape(b)}(?![A-Za-z0-9])")
        a = ann[(ann.t >= t - D) & (ann.t < t + 2 * D)]
        hits = a[a.title.str.contains(pat)]
        src = sorted({CAT.get(int(c), str(c)) for c in hits.cat})
        for m, ts, name in starts:
            if m == s and t - D <= ts < t + 2 * D:
                src.append(f"листинг {name}")
        bt, md = (btc.get(t, np.nan) if btc is not None else np.nan), med.get(t, np.nan)
        same = (v > 0 and ((bt >= 5) or (md >= 5))) or (v < 0 and ((bt <= -5) or (md <= -5)))
        mk = bool(same) and abs(v) < 3 * max(abs(md), abs(bt) if np.isfinite(bt) else 0, 1)   # монета не сильно оторвалась
        cd = None
        if cd_ok and toprank.get(s, 999) < 250 and cd_calls < 350 and len(b) >= 3 and b not in COMMON:
            cd = coindesk(b, t)
            cd_calls += 1
            cd_good += cd is not None
            if cd_calls >= 5 and cd_good == 0:
                cd_ok = False
            time.sleep(2)
        if cd:
            src.append("новости (GDELT)")
        kind = ("весь рынок" if mk else None) or (src[0] if src else "новости не нашли")
        if src and not mk:
            pr = ["Binance: делистинг", "Binance: листинг/запуск", "листинг Upbit", "листинг Bithumb", "листинг Coinbase",
                  "Binance: новости", "новости (GDELT)"]
            kind = next(p for p in pr if p in src)
        c = C[s]
        row = {"монета": s, "дата": pd.to_datetime(t, unit="ms").strftime("%Y-%m-%d"), "ход дня %": round(v, 1),
               "направление": "рост" if v > 0 else "падение", "тип": kind, "источники": "; ".join(src),
               "место по обороту": toprank.get(s), "заголовки Binance": " | ".join(hits.title.head(3)),
               "новости (GDELT)": " | ".join((cd or [])[:3])}
        for n in (1, 3, 7):
            t1 = t + n * D
            row[f"+{n}д %"] = round((c.get(t1, np.nan) / c[t] - 1) * 100, 1) if t1 in c.index else None
        rows.append(row)
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/moves.csv", index=False)

    def cell(x):
        x = x.dropna()
        return f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
    L = ["# Сильные движения 2026 (±20% за день) и новости", "", __doc__.strip(), "",
         f"Событий: {len(d)} (рост {int((d['направление'] == 'рост').sum())}, падение {int((d['направление'] == 'падение').sum())}); "
         f"GDELT {'работал' if cd_ok else 'не отдал данные'} (запросов {cd_calls})", "",
         "## Доля по типам новостей", "", d.groupby(["направление", "тип"]).size().unstack(0).fillna(0).astype(int).to_markdown(), "",
         "## Что было дальше (ход от закрытия дня движения): среднее / медиана (доля > 0, n)", ""]
    for dr, g in d.groupby("направление"):
        t = pd.DataFrame({k: {f"+{n}д %": cell(x[f"+{n}д %"]) for n in (1, 3, 7)} for k, x in g.groupby("тип")}).T
        L += [f"### {dr}", "", t.to_markdown(), ""]
    L += ["## Топ-200 по обороту отдельно", ""]
    for dr, g in d[d["место по обороту"] < 200].groupby("направление"):
        t = pd.DataFrame({k: {f"+{n}д %": cell(x[f"+{n}д %"]) for n in (1, 3, 7)} | {"n": len(x)} for k, x in g.groupby("тип")}).T
        L += [f"### {dr}", "", t.to_markdown(), ""]
    L += ["## Примеры с новостями", "", d[d["тип"] != "новости не нашли"].sort_values("ход дня %", key=abs, ascending=False)
          .head(25)[["дата", "монета", "ход дня %", "тип", "заголовки Binance", "новости (GDELT)", "+3д %"]].to_markdown(index=False), ""]
    open(f"{OUT}/news_summary.md", "w").write("\n".join(L))
    print("\n".join(L)[:12000])


if __name__ == "__main__":
    main()
