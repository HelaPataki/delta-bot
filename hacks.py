"""
Взломы протоколов и цена их токена на фьючерсах Binance (идея 21.12.2026).
ДАННЫЕ: база взломов DefiLlama (api.llama.fi/hacks: дата, протокол, сумма, тип), токен протокола — по
  api.llama.fi/protocols (symbol); берём только токены с USDT-перпом Binance (архив). Дата взлома — день (UTC),
  точного часа нет, поэтому вход только со следующего дня.
ДЕНЬ 0 — день взлома (часть падения могла пройти до новости). ВХОД по открытию дня +1 (00:00 UTC).
  шорт: держим 1 / 3 / 7 / 14 дней, стоп 20 / 30%; лонг (паника перегнута?): то же, стоп 20%.
  Комиссия 0,1%. Группы: сумма взлома к капе/обороту, падение в день 0, годы. Контроль — BTC за те же дни.
"""
import datetime as dt
import os

import numpy as np
import pandas as pd
import requests

import history as Hst
import pump_life as PL

OUT = "results/hacks"


def daily(sym, d0=dt.date(2020, 1, 1), d1=dt.date(2026, 11, 30)):
    parts = []
    for m in Hst.months(max(d0, dt.date(2020, 1, 1)), min(d1, dt.date(2026, 11, 30))):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/1d/{sym}-1d-{m:%Y-%m}.zip")
        if f is not None:
            parts.append(f)
    for d in (pd.date_range("2026-12-01", "2026-12-20") if d1 >= dt.date(2026, 12, 1) else []):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1d/{sym}-1d-{d:%Y-%m-%d}.zip")
        if f is not None:
            parts.append(f)
    if not parts:
        return None
    f = pd.concat(parts)
    f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4, 7]].astype(float)
    f.columns = ["t", "o", "h", "l", "c", "qv"]
    f["d"] = pd.to_datetime(f.t, unit="ms").dt.date
    return f.drop_duplicates("t").sort_values("t").reset_index(drop=True)


def trade(k, i, n, side, stop):
    en = k.o[i]
    j = min(len(k) - 1, i + n - 1)
    for x in range(i, j + 1):
        if side == "шорт" and k.h[x] >= en * (1 + stop / 100):
            return -stop - 0.1
        if side == "лонг" and k.l[x] <= en * (1 - stop / 100):
            return -stop - 0.1
    r = (k.c[j] / en - 1) * 100
    return (-r if side == "шорт" else r) - 0.1


def main():
    os.makedirs(OUT, exist_ok=True)
    H = pd.DataFrame(requests.get("https://api.llama.fi/hacks", timeout=60).json())
    P = pd.DataFrame(requests.get("https://api.llama.fi/protocols", timeout=60).json())
    H.to_csv(f"{OUT}/hacks_raw.csv.gz", index=False)
    print("взломов", len(H), list(H.columns))
    perps = set(Hst.list_symbols())
    sym_by_id = {str(r["id"]): r.get("symbol") for r in P.to_dict("records")}
    sym_by_name = {str(r["name"]).lower(): r.get("symbol") for r in P.to_dict("records")}
    rows = []
    for h in H.to_dict("records"):
        s = sym_by_id.get(str(h.get("defillamaId"))) or sym_by_name.get(str(h.get("name", "")).lower())
        if not s or s == "-" or not isinstance(s, str):
            continue
        sym = f"{s.upper()}USDT"
        for pre in ("", "1000"):
            if pre + sym in perps:
                rows.append({"perp": pre + sym, "date": dt.datetime.utcfromtimestamp(int(h["date"])).date(), "name": h.get("name"),
                             "amount $M": (h.get("amount") or 0) / 1e6, "class": h.get("classification"), "technique": h.get("technique"),
                             "returned $M": (h.get("returnedFunds") or 0) / 1e6})
                break
    E = pd.DataFrame(rows).drop_duplicates(["perp", "date"])
    print("с перпом Binance", len(E))
    from concurrent.futures import ThreadPoolExecutor
    btc = daily("BTCUSDT", dt.date(2020, 1, 1), dt.date(2026, 12, 31))
    recs = E.to_dict("records")
    def load(e):
        return daily(e["perp"], e["date"] - dt.timedelta(days=10), e["date"] + dt.timedelta(days=20))
    with ThreadPoolExecutor(12) as ex:
        ks = list(ex.map(load, recs))
    R = []
    for e, k in zip(recs, ks):
        if k is None:
            continue
        idx = np.nonzero(k.d.to_numpy() == e["date"])[0]
        if not len(idx) or idx[0] < 1 or idx[0] + 15 > len(k):
            continue
        i0 = idx[0]; i = i0 + 1
        r = dict(e, year=e["date"].year, **{"день 0 %": (k.c[i0] / k.c[i0 - 1] - 1) * 100,
                                          "оборот $M": k.qv[i0 - 7:i0].mean() / 1e6})
        bi = int(np.searchsorted(btc.t.to_numpy(), k.t[i]))
        for n in (1, 3, 7, 14):
            r[f"ход {n}д"] = (k.c[i + n - 1] / k.o[i] - 1) * 100
            r[f"BTC {n}д"] = (btc.c[bi + n - 1] / btc.o[bi] - 1) * 100 if bi + n - 1 < len(btc) else np.nan
            for st in (20, 30):
                r[f"шорт {n}д с{st}"] = trade(k, i, n, "шорт", st)
            r[f"лонг {n}д с20"] = trade(k, i, n, "лонг", 20)
        R.append(r)
    R = pd.DataFrame(R)
    R["сумма к обороту"] = R["amount $M"] / R["оборот $M"].replace(0, np.nan)
    R.to_csv(f"{OUT}/hacks_events.csv", index=False)
    cols = ["день 0 %", "ход 1д", "ход 3д", "ход 7д", "ход 14д", "BTC 7д", "шорт 3д с20", "шорт 7д с20", "шорт 14д с30", "лонг 3д с20", "лонг 7д с20"]
    L = ["# Взломы протоколов", "", __doc__.strip(), "", f"Взломов в базе: {len(H)}; с перпом Binance и ценой: {len(R)}", ""]

    def tb(df, g):
        t = df.groupby(g, observed=True)[cols].mean().round(2)
        t["n"] = df.groupby(g, observed=True).size()
        t["шорт 7д в плюсе %"] = df.groupby(g, observed=True)["шорт 7д с20"].apply(lambda x: (x > 0).mean() * 100).round(0)
        return t.to_markdown()
    R["все"] = "все"
    R["день 0"] = pd.cut(R["день 0 %"], [-100, -15, -5, 0, 1000])
    R["сумма"] = pd.cut(R["amount $M"], [0, 1, 10, 50, 1e6])
    R["сумма/оборот"] = pd.cut(R["сумма к обороту"], [0, 0.05, 0.3, 1, 1e9])
    for g in ("все", "year", "день 0", "сумма", "сумма/оборот", "class"):
        L += [f"## По «{g}»", "", tb(R, g), ""]
    L += ["## Все события", "", R[["date", "perp", "name", "amount $M", "день 0 %", "ход 1д", "ход 7д", "шорт 7д с20"]].round(1).to_markdown(index=False)]
    open(f"{OUT}/hacks_summary.md", "w").write("\n".join(L))
    print("\n".join(L[:60]))


if __name__ == "__main__":
    main()
