"""Листинг на Bithumb / Coinbase → шорт фьючерса Binance (идея 18.12.2026, по аналогии с Upbit-шортом).

EXCHANGE=bithumb: открытое API Bithumb v1 (как у Upbit): первая часовая свеча рынка KRW-<монета> = старт торгов.
EXCHANGE=coinbase: api.exchange.coinbase.com: первая часовая свеча пары <монета>-USD = старт торгов.
Только монеты с USDT-фьючерсом Binance старше 1 суток на момент старта, старты с 2023 года. Делистнутые пары биржи
могут не отдавать — это перекос в пользу «выживших», как и у Upbit.
Шорт фьючерса Binance с открытия часа T+0 / +1 / +4 / +24 ч; выход 1 / 3 / 7 дней; стопы без / 25 / 40%;
и вариант бота «с30 т0 7д» (как у Upbit-шорта). Комиссия 0,1%, фандинг из архива.
КОНТРОЛЬ: тот же шорт той же монеты за 30 и через 30 дней от листинга (если нет другого листинга рядом) —
отделяет эффект листинга от того, что эти монеты просто падают.
Помечаем совпадения со стартом на Upbit (±3 дня) — там эффект смешан. Живых ботов не трогает.
"""
import os
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

os.environ.setdefault("START", "2022-06-01")
import history as Hst  # noqa: E402
from spot_listing import load_window  # noqa: E402
from spot_listing2 import funding  # noqa: E402
from upbit_grid import trade  # noqa: E402
from upbit_listing import short  # noqa: E402

EX = os.environ.get("EXCHANGE", "bithumb")
OUT = "results/cex_listing"
H, D = 3600_000, 86_400_000
SINCE = pd.Timestamp("2023-01-01", tz="UTC")
UA = {"User-Agent": "Mozilla/5.0"}


def req(url, **p):
    for i in range(6):
        try:
            r = requests.get(url, params=p, headers=UA, timeout=20)
            if r.status_code == 200:
                time.sleep(0.2)
                return r.json()
            if r.status_code == 429:
                time.sleep(2 + 2 * i)
                continue
            print("HTTP", r.status_code, url, str(p)[:80], r.text[:120], flush=True)
            return None
        except requests.RequestException:
            time.sleep(2 + 2 * i)
    return None


# ---------- Bithumb (API как у Upbit) ----------
BT = "https://api.bithumb.com/v1"


def bt_first_hour(market):
    to, first_day = None, None
    while True:
        p = {"market": market, "count": 200}
        if to:
            p["to"] = to
        j = req(BT + "/candles/days", **p)
        if not j:
            break
        first_day = j[-1]["candle_date_time_utc"]
        if len(j) < 200:
            break
        if pd.Timestamp(first_day, tz="UTC") < SINCE:
            return None
        to = first_day.replace("T", " ")
    if not first_day or pd.Timestamp(first_day, tz="UTC") < SINCE:
        return None
    end = (pd.Timestamp(first_day) + pd.Timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    j = req(BT + "/candles/minutes/60", market=market, to=end, count=24)
    if not j:
        return None
    return int(pd.Timestamp(j[-1]["candle_date_time_utc"], tz="UTC").timestamp() * 1000)


def bt_markets():
    return [(m["market"], m["market"][4:]) for m in req(BT + "/market/all") or [] if m["market"].startswith("KRW-")]


# ---------- Coinbase ----------
CB = "https://api.exchange.coinbase.com"


def cb_markets():
    return [(p["id"], p["base_currency"]) for p in req(CB + "/products") or []
            if p.get("quote_currency") == "USD"]


def cb_first_hour(pid):
    # дневные свечи окнами по 300 дней от 2022-12-01; первая найденная = первый день торгов
    t = pd.Timestamp("2022-12-01", tz="UTC")
    now = pd.Timestamp.now(tz="UTC")
    first = None
    while t < now:
        e = min(t + pd.Timedelta(days=299), now)
        j = req(f"{CB}/products/{pid}/candles", granularity=86400, start=t.isoformat(), end=e.isoformat())
        if j:
            first = min(x[0] for x in j)
            break
        t = e
    if first is None:
        return None
    d0 = pd.Timestamp(first, unit="s", tz="UTC")
    if d0 < SINCE + pd.Timedelta(days=1):           # торговалась ещё до 2023 (или в окне, начатом раньше)
        j = req(f"{CB}/products/{pid}/candles", granularity=86400, start=(d0 - pd.Timedelta(days=5)).isoformat(),
                end=d0.isoformat())
        if j or d0 < SINCE:
            return None
    j = req(f"{CB}/products/{pid}/candles", granularity=3600, start=d0.isoformat(),
            end=(d0 + pd.Timedelta(hours=36)).isoformat())
    if not j:
        return None
    return int(min(x[0] for x in j)) * 1000


def main():
    os.makedirs(OUT, exist_ok=True)
    mk = bt_markets() if EX == "bithumb" else cb_markets()
    perps = set(Hst.list_symbols())
    cands = [(m, next((x for x in (b + "USDT", "1000" + b + "USDT") if x in perps), None)) for m, b in mk]
    cands = [(m, s) for m, s in cands if s]
    print(EX, "рынков:", len(mk), "с фьючерсом Binance:", len(cands), flush=True)
    fh = bt_first_hour if EX == "bithumb" else cb_first_hour
    with ThreadPoolExecutor(3) as ex:
        ts = list(ex.map(lambda c: fh(c[0]), cands))
    ev = [{"рынок": m, "монета": s, "T": t} for (m, s), t in zip(cands, ts) if t]
    print("стартов с 2023:", len(ev), flush=True)
    up = pd.read_csv("results/upbit_listing/upbit_starts.csv")
    upd = dict(zip(up["монета"], up["T"]))
    pd.DataFrame(ev).to_csv(f"{OUT}/{EX}_starts.csv", index=False)

    def fetch(e):
        try:
            return (load_window(e["монета"], e["T"] - 35 * D, e["T"] + 40 * D),
                    funding(e["монета"], e["T"] - 35 * D, e["T"] + 40 * D))
        except Exception as x:  # noqa: BLE001
            print(e["монета"], x)
            return None, None
    with ThreadPoolExecutor(8) as ex:
        data = list(ex.map(fetch, ev))
    rows = []
    for e, (k, f) in zip(ev, data):
        if k is None or k.empty or k.open_time.min() > e["T"] - D:
            continue
        k = k.set_index("open_time")
        T = e["T"]
        if T - 6 * H not in k.index:
            continue
        w = k.loc[T - 6 * H:T + 2 * H]
        r = {"монета": e["монета"], "старт (UTC)": pd.to_datetime(T, unit="ms").strftime("%Y-%m-%d %H:%M"),
             "год": pd.to_datetime(T, unit="ms").year,
             "рядом Upbit": bool(e["монета"] in upd and abs(upd[e["монета"]] - T) <= 3 * D),
             "памп до пика %": round((w.high.max() / k.open[T - 6 * H] - 1) * 100, 1)}
        for lag in (0, 1, 4, 24):
            for days in (1, 3, 7):
                for st in (0, 25, 40):
                    r[f"+{lag}ч {days}д {'без стопа' if not st else f'стоп {st}'}"] = short(k, f, T + lag * H, days, st)
        te = T + H
        if te in k.index:
            v, tx = trade(k, te, 30, 0, 7, 0)
            if v is not None and f is not None:
                v += f[(f.t >= te) & (f.t < tx)].r.sum() * 100
            r["бот с30 т0 7д"] = None if v is None else round(v, 2)
        ctl = []
        for sh in (-30 * D, 30 * D):
            tc = T + H + sh
            if tc in k.index:
                v, tx = trade(k, tc, 30, 0, 7, 0)
                if v is not None:
                    if f is not None:
                        v += f[(f.t >= tc) & (f.t < tx)].r.sum() * 100
                    ctl.append(v)
        r["контроль с30 т0 7д"] = round(sum(ctl) / len(ctl), 2) if ctl else None
        rows.append(r)
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/{EX}_trades.csv", index=False)

    def cell(x):
        x = x.dropna()
        return f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
    md = [f"# {EX}", "", __doc__.strip(), "", f"Событий с ценами: {len(d)}; по годам {d.groupby('год').size().to_dict()}; "
          f"рядом со стартом Upbit: {int(d['рядом Upbit'].sum())}", "",
          f"Памп от T−6 ч до пика: среднее {d['памп до пика %'].mean():.1f}%, медиана {d['памп до пика %'].median():.1f}%", "",
          "Ячейки: среднее / медиана (доля в плюсе, сделок), шорт, % с фандингом и комиссией.", ""]
    for title, g in (("Все события", d), ("Без совпадений с Upbit", d[~d["рядом Upbit"]])):
        tab = []
        for c in ["бот с30 т0 7д", "контроль с30 т0 7д"] + [c for c in d.columns if c.startswith("+")]:
            row = {"вариант": c}
            for p, gp in list(g.groupby("год")) + [("все", g)]:
                row[str(p)] = cell(gp[c])
            tab.append(row)
        md += [f"## {title}", "", pd.DataFrame(tab).to_markdown(index=False), ""]
    open(f"{OUT}/{EX}_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:8000])


if __name__ == "__main__":
    main()
