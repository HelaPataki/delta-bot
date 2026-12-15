"""Листинг на Upbit (Корея) → фьючерс Binance (идея 15.12.2026). Шорт «второй волны» после пампа.

Ленту объявлений Upbit с серверов GitHub закрывает Cloudflare, поэтому время листинга берём из открытого API
  Upbit: первая часовая свеча рынка KRW-<монета> = старт торгов (объявление обычно за 0–3 ч до него).
  Только монеты, что торгуются на Upbit сейчас (делистнутые API не отдаёт), старт KRW-торгов с 2023 года,
  USDT-фьючерс Binance — за ≥ 1 сутки до старта.
ПАМП: ход фьючерса от открытия часа T−6 ч (до объявления) до максимума за [T−6 ч, T+2 ч].
ШОРТ на фьючерсе Binance с открытия часа: T (старт торгов на Upbit), T+1 ч, T+4 ч, T+24 ч.
  Выход через 1 / 3 / 7 дней; стопы без / 25 / 40%; комиссия 0,1%; фандинг из архива. По годам.
Живых ботов не трогает.
"""
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests

os.environ.setdefault("START", "2022-06-01")
import history as Hst  # noqa: E402
from spot_listing import load_window  # noqa: E402
from spot_listing2 import funding  # noqa: E402

OUT = "results/upbit_listing"
UP = "https://api.upbit.com/v1"
H, D, FEE = 3600_000, 86_400_000, 0.1
SINCE = pd.Timestamp("2023-01-01", tz="UTC")


def up(path, **p):
    for i in range(6):
        try:
            r = requests.get(UP + path, params=p, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
            if r.status_code == 200:
                time.sleep(0.15)
                return r.json()
            if r.status_code == 429:
                time.sleep(2 + 2 * i)
                continue
            return None
        except requests.RequestException:
            time.sleep(2 + 2 * i)
    return None


def first_hour(market):
    """Первая часовая свеча рынка (UTC ms) или None, если торги начались до SINCE."""
    to, first_day = None, None
    while True:
        p = {"market": market, "count": 200}
        if to:
            p["to"] = to
        j = up("/candles/days", **p)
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
    j = up("/candles/minutes/60", market=market, to=end, count=24)
    if not j:
        return None
    return int(pd.Timestamp(j[-1]["candle_date_time_utc"], tz="UTC").timestamp() * 1000)


def short(k, f, te, days, stop):
    if te not in k.index:
        return None
    p0 = k.open[te]
    w = k.loc[te:te + days * D - H]
    if len(w) < days * 24 * 0.9:
        return None
    if stop and (w.high.max() / p0 - 1) * 100 >= stop:
        r = -stop - FEE
    else:
        r = (1 - k.open.get(te + days * D, w.close.iloc[-1]) / p0) * 100 - FEE
    if f is not None:
        r += f[(f.t >= te) & (f.t < te + days * D)].r.sum() * 100
    return round(r, 2)


def main():
    os.makedirs(OUT, exist_ok=True)
    mk = [m["market"] for m in up("/market/all") or [] if m["market"].startswith("KRW-")]
    perps = set(Hst.list_symbols())
    cands = []
    for m in mk:
        b = m[4:]
        s = next((x for x in (b + "USDT", "1000" + b + "USDT") if x in perps), None)
        if s:
            cands.append((m, s))
    print("KRW-рынков:", len(mk), "с фьючерсом Binance:", len(cands), flush=True)
    ev = []
    for m, s in cands:
        t = first_hour(m)
        if t:
            ev.append({"upbit": m, "монета": s, "T": t})
    print("стартов KRW с 2023:", len(ev), flush=True)
    pd.DataFrame(ev).to_csv(f"{OUT}/upbit_starts.csv", index=False)

    def fetch(e):
        try:
            return load_window(e["монета"], e["T"] - 3 * D, e["T"] + 9 * D), funding(e["монета"], e["T"], e["T"] + 9 * D)
        except Exception as ex:  # noqa: BLE001
            print(e["монета"], ex)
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
        r = {"монета": e["монета"], "старт Upbit (UTC)": pd.to_datetime(T, unit="ms").strftime("%Y-%m-%d %H:%M"),
             "год": pd.to_datetime(T, unit="ms").year,
             "памп до пика %": round((w.high.max() / k.open[T - 6 * H] - 1) * 100, 1),
             "пик: часов от старта": int((w.high.idxmax() - T) / H)}
        for lag in (0, 1, 4, 24):
            for days in (1, 3, 7):
                for st in (0, 25, 40):
                    r[f"+{lag}ч {days}д {'без стопа' if not st else f'стоп {st}'}"] = short(k, f, T + lag * H, days, st)
        rows.append(r)
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/upbit_trades.csv", index=False)
    md = [__doc__, f"\nСобытий с ценами: {len(d)}; по годам {d.groupby('год').size().to_dict()}\n",
          f"Памп от T−6 ч до пика: среднее {d['памп до пика %'].mean():.1f}%, медиана {d['памп до пика %'].median():.1f}%\n",
          "Ячейки: среднее / медиана (доля в плюсе, сделок), шорт, % с фандингом и комиссией.\n"]
    tab = []
    for c in [c for c in d.columns if c.startswith("+")]:
        row = {"вариант": c}
        for p, gp in list(d.groupby("год")) + [("все", d)]:
            x = gp[c].dropna()
            row[str(p)] = f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
        tab.append(row)
    md.append(pd.DataFrame(tab).to_markdown(index=False))
    big = d[d["памп до пика %"] >= 20]
    md.append(f"\n### Только с пампом ≥ 20% ({len(big)})\n")
    tab = []
    for c in [c for c in d.columns if c.startswith("+") and ("3д" in c or "7д" in c)]:
        x = big[c].dropna()
        tab.append({"вариант": c, "все годы": f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"})
    md.append(pd.DataFrame(tab).to_markdown(index=False))
    open(f"{OUT}/upbit_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:6000])


if __name__ == "__main__":
    main()
