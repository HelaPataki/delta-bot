"""
Неделя после всплеска по одной монете: как менялись показатели каждые 4 часа (время — Киев).
Цена, объём фьючерса и спота, доля спота, агрессивные покупки (taker) на фьючерсе и споте, OI, L/S толпы и топов,
фандинг, премия фьючерса к споту.

CASES — «МОНЕТА|ГГГГ-ММ-ДД ЧЧ:ММ (Киев, открытие свечи всплеска)|дней после; ...». Результат: results/coin_week/<монета>_<дата>.md
"""

import datetime as dt
import os

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2021-01-01")
import history as Hst  # noqa: E402
import pump_life as PL  # noqa: E402
import vol_spike_spot as VS  # noqa: E402

DIR = "results/coin_week"
H, D = 3600 * 1000, 24 * 3600 * 1000
from zoneinfo import ZoneInfo  # noqa: E402
KYIV = ZoneInfo("Europe/Kyiv")


def kyiv_ms(s):
    t = pd.Timestamp(s, tz="Europe/Kyiv")
    return int(t.tz_convert("UTC").value // 10**6)


def run(sym, start_kyiv, days_after):
    t0 = kyiv_ms(start_kyiv)
    d0 = (dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc) - dt.timedelta(days=4)).date()
    d1 = (dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc) + dt.timedelta(days=days_after + 1)).date()
    fut = PL.klines_any("um", sym, d0, d1)
    spot = PL.klines_any("spot", Hst.base_asset(sym) + "USDT", d0, d1)
    met = PL.metrics(sym, {d0 + dt.timedelta(days=i) for i in range((d1 - d0).days + 1)})
    fund = PL.funding(sym, d0)
    mult = VS.mult_of(sym)
    A = {k: PL.AsOf(met, k) for k in ("oi_usd", "glob", "top_pos", "top_acc")} if met is not None else {}
    rows = []
    start = t0 - 3 * D
    end = t0 + days_after * D
    for a in range(int(start), int(end), 4 * H):
        b = a + 4 * H
        f = fut[(fut.open_time >= a) & (fut.open_time < b)] if fut is not None else pd.DataFrame()
        s = spot[(spot.open_time >= a) & (spot.open_time < b)] if spot is not None else pd.DataFrame()
        if not len(f):
            continue
        fq, sq = f.quote_volume.sum(), (s.quote_volume.sum() if len(s) else 0.0)
        r = {"свеча (Киев)": dt.datetime.fromtimestamp(a / 1000, KYIV).strftime("%d.%m %H:%M") + (" ◀ всплеск" if a == t0 else ""),
             "цена": f.close.iloc[-1], "свеча %": (f.close.iloc[-1] / f.open.iloc[0] - 1) * 100,
             "объём фьюч $M": fq / 1e6, "объём спот $M": sq / 1e6,
             "доля спота %": sq / (sq + fq) * 100 if (sq + fq) > 0 else np.nan,
             "покупки фьюч %": f.taker_buy_quote_volume.sum() / fq * 100 if fq > 0 else np.nan,
             "покупки спот %": s.taker_buy_quote_volume.sum() / sq * 100 if sq > 0 else np.nan}
        if A:
            r["OI $M"] = A["oi_usd"].at(b, 2 * H) / 1e6
            r["L/S толпа"] = A["glob"].at(b, 2 * H)
            r["L/S топы поз."] = A["top_pos"].at(b, 2 * H)
            r["L/S топы акк."] = A["top_acc"].at(b, 2 * H)
        if fund is not None and len(fund):
            ff = fund[fund.t <= b]
            r["фандинг %"] = float(ff.rate8.iloc[-1]) if len(ff) else np.nan
        if len(s):
            r["премия фьюча %"] = (f.close.iloc[-1] / (s.close.iloc[-1] * mult) - 1) * 100
        rows.append(r)
    t = pd.DataFrame(rows)
    if "OI $M" in t:
        t.insert(t.columns.get_loc("OI $M") + 1, "OI изм. %", t["OI $M"].pct_change() * 100)
    fmt = {"цена": "{:.5g}", "свеча %": "{:+.1f}", "объём фьюч $M": "{:.1f}", "объём спот $M": "{:.1f}", "доля спота %": "{:.0f}",
           "покупки фьюч %": "{:.0f}", "покупки спот %": "{:.0f}", "OI $M": "{:.1f}", "OI изм. %": "{:+.1f}", "L/S толпа": "{:.2f}",
           "L/S топы поз.": "{:.2f}", "L/S топы акк.": "{:.2f}", "фандинг %": "{:+.4f}", "премия фьюча %": "{:+.2f}"}
    for c, f_ in fmt.items():
        if c in t:
            t[c] = t[c].map(lambda v: f_.format(v) if v == v else "—")
    return t


def main():
    os.makedirs(DIR, exist_ok=True)
    cases = [c.strip().split("|") for c in os.environ["CASES"].split(";") if c.strip()]
    for c in cases:
        sym, start = c[0].strip(), c[1].strip()
        days = int(c[2]) if len(c) > 2 and c[2].strip() else 7
        t = run(sym, start, days)
        name = f"{sym}_{start[:10]}"
        txt = [f"# {sym}: 3 дня до и {days} дней после всплеска {start} (Киев), свечи 4h", "",
               "Покупки % — доля агрессивных покупок (taker buy) в объёме, 50% = поровну. Доля спота — спот / (спот + фьючерс). "
               "L/S — на закрытии свечи. Фандинг — последняя ставка, % за 8 ч. Премия — фьючерс к споту.", "", t.to_markdown(index=False)]
        open(f"{DIR}/{name}.md", "w").write("\n".join(txt))
        print("\n".join(txt))


if __name__ == "__main__":
    main()
