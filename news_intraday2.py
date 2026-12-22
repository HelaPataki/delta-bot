"""
Новостной шорт С ФИЛЬТРОМ ОБОРОТА: проверять каждый час вместо 00:00 UTC (22.12.2026). Основа — news_intraday.py, годы 2024–2026.
Фильтр: медиана дневного оборота за 7 дней до дня падения ≥ $10M и ≥ 3 дней истории (как в боте).
Каждый час: монета ≤ −20 / −25 / −30% к закрытию прошлого дня И о ней уже писали → вход в следующий час; стоп 40%, выход тот же (5 дней).
Новость без точного времени (в архиве стоит 00:00) считается известной только с конца своей даты. Фандинг учтён (просто держим).
"""
import glob
import re
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import levtier as LT

import os
YR = int(os.environ["NEWS_YEAR"]); SRC = os.environ["NEWS_SRC"]; EV = os.environ["NEWS_EV"]
OUT = "results/news_intraday2"; os.makedirs(OUT, exist_ok=True)
from spot_listing2 import funding
D, H = 86400_000, 3600_000
Y0, Y1 = pd.Timestamp(f"{YR}-01-01", tz="UTC"), pd.Timestamp("2026-12-01" if YR == 2026 else f"{YR + 1}-01-01", tz="UTC")
src_nw = open("server/news_watch.py", encoding="utf-8").read()
NS = {"re": re}
for nm_ in ("COMMON", "WORDS"):
    exec(re.search(rf'^{nm_} = set\(""".*?"""\.split\(\)\)', src_nw, re.S | re.M).group(0), NS)
COMMON, WORDS = NS["COMMON"], NS["WORDS"]


def base(sym):
    b = sym[:-4]
    for p in ("1000000", "10000", "1000"):
        if b.startswith(p) and len(b) > len(p):
            return b[len(p):]
    return b


def pat(b, nm):
    ps = [rf"\${re.escape(b)}\b", rf"\({re.escape(b)}\)", rf"\b{re.escape(b)}USDT\b"]
    if len(b) >= 3 and b not in COMMON:
        ps.append(rf"(?<![A-Za-z0-9$]){re.escape(b)}(?![A-Za-z0-9])")
    n = nm.get(b)
    if isinstance(n, str) and len(n) >= 5 and n.lower() not in WORDS and n.upper() not in COMMON:
        ps.append(rf"(?i:\b{re.escape(n)}\b)")
    return re.compile("|".join(ps))


def trade(k, i, day):
    en = k.o[i]; end = day + D + 5 * D
    w = k[(k.t >= k.t[i]) & (k.t < end)]
    if (w.h.to_numpy() >= en * 1.4).any():
        return -40.1
    return (1 - w.c.iloc[-1] / en) * 100 - 0.1


def main():
    files = sorted(glob.glob(f"{SRC}/articles.csv.gz") + glob.glob(f"{SRC}/site_*.csv.gz") + glob.glob(f"{SRC}/tg_*.csv.gz"))
    A = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    A["ms"] = [int(x.timestamp() * 1000) for x in pd.to_datetime(A.ts, utc=True, format="mixed")]
    A["title"] = [x if isinstance(x, str) else "" for x in A.title]
    A["tg"] = A.src.astype(str).str.startswith("tg:")
    exact = A["tg"] | (A.ms % D != 0)
    A["avail"] = np.where(exact, A.ms, (A.ms // D) * D + D)       # статья без часа — известна с конца своей даты
    A = A.sort_values("avail").reset_index(drop=True)
    av, ms, tit = A.avail.to_numpy(), A.ms.to_numpy(), A.title.to_numpy()
    print("новостей", len(A), "из них с точным временем", int(exact.sum()), flush=True)
    import news_hist
    nm = news_hist.names()
    print("имён CoinGecko", len(nm), flush=True)
    try:
        import tradfi
        tf = set(tradfi.TRADFI)
    except Exception:  # noqa: BLE001
        tf = set()
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tf and s != "USDCUSDT"]

    def load(s):
        try:
            return s, LT.hours(s, pd.Timestamp(f"{YR - 1}-12-20"), pd.Timestamp("2026-12-07" if YR == 2026 else f"{YR + 1}-01-07"))
        except Exception:  # noqa: BLE001
            return s, None
    with ThreadPoolExecutor(16) as ex:
        K = {s: k for s, k in ex.map(load, syms) if k is not None and len(k) > 100}
    print("монет", len(K), flush=True)
    chg = {}
    for s, k in K.items():
        k["day"] = (k.t // D) * D
        dc = k.groupby("day").c.last()
        k["pc"] = k.day.map(dc.shift(1))
        k["dchg"] = (k.c / k.pc - 1) * 100
        q = k.groupby("day").qv.sum()
        k["med7"] = k.day.map(q.shift(1).rolling(7, min_periods=3).median()); k["ok"] = k.med7 >= 10e6
        chg[s] = k.set_index("t")["dchg"]
    allc = pd.concat(chg, axis=1)
    med = allc.median(axis=1); btc = allc["BTCUSDT"]

    def market(t, v):
        b, m = btc.get(t, np.nan), med.get(t, np.nan)
        same = (b <= -5) or (m <= -5)
        return bool(same) and abs(v) < 3 * max(abs(m) if np.isfinite(m) else 0, abs(b) if np.isfinite(b) else 0, 1)

    pats = {}
    ms_order = np.argsort(ms); ms_s = ms[ms_order]

    def ment(s, a, b, by_avail=True):
        p = pats.setdefault(s, pat(base(s), nm))
        if by_avail:
            lo, hi = np.searchsorted(av, a), np.searchsorted(av, b)
            idx = range(lo, hi)
        else:
            lo, hi = np.searchsorted(ms_s, a), np.searchsorted(ms_s, b)
            idx = ms_order[lo:hi]
        return [j for j in idx if p.search(tit[j])]

    rows = []
    ev = pd.read_csv(f"{EV}/events.csv")
    ev = ev[ev["направление"] == "падение"]
    deli = ev["делистинг рядом"].astype(bool) | ev["тип"].astype(str).str.contains("делистинг")
    news_any = ev["группа"].isin(["новости только после", "до: только обзоры/прочее"]) | ev["группа"].str.startswith("до движения")
    evA = ev[news_any & ~deli & (ev["новостей к закрытию дня"] > 0) & (ev["тип"] != "весь рынок")]
    for e in evA.to_dict("records"):
        s = e["монета"]; k = K.get(s)
        if k is None:
            continue
        k = k.reset_index(drop=True)
        day = int(pd.Timestamp(e["дата"], tz="UTC").timestamp() * 1000)
        i = int(np.searchsorted(k.t.to_numpy(), day + D))
        if i < len(k) and k.t[i] == day + D:
            rows.append({"фильтр": bool(k.ok[i - 1]), "вход": int(k.t[i]), "монета": s, "день": e["дата"], "вариант": "как сейчас (00:00)",
                         "падение на входе %": (k.o[i] / k.pc[i - 1] - 1) * 100 if i else np.nan,
                         "r": trade(k, i, day), "день закрылся ≤ −20%": True})
    print("как сейчас:", len(rows), flush=True)
    for thr in (20, 25, 30):
        n0 = len(rows)
        for s, k in K.items():
            if s == "BTCUSDT":
                continue
            k = k.reset_index(drop=True)
            tt = k.t.to_numpy(); last = -10**15
            sub = k[(k.t >= Y0.timestamp() * 1000) & (k.t < Y1.timestamp() * 1000)]
            for day, g in sub.groupby("day"):
                if g.dchg.min() > -thr or day - last < 3 * D or not g.ok.iloc[0]:
                    continue
                near = ment(s, day - D, day + 3 * D, by_avail=False)
                if any(re.search(r"delist|下架", tit[j], re.I) for j in near):
                    continue
                for h in g.to_dict("records"):
                    if h["dchg"] > -thr or market(h["t"], h["dchg"]):
                        continue
                    if not ment(s, day - D, h["t"] + H):
                        continue
                    i = int(np.searchsorted(tt, h["t"] + H))
                    if i >= len(k):
                        break
                    rows.append({"фильтр": True, "вход": int(k.t[i]), "монета": s, "день": pd.Timestamp(day, unit="ms").strftime("%Y-%m-%d"), "вариант": f"внутри дня −{thr}%",
                                 "падение на входе %": (k.o[i] / h["pc"] - 1) * 100, "r": trade(k, i, day),
                                 "день закрылся ≤ −20%": bool(g.dchg.iloc[-1] <= -20)})
                    last = day
                    break
        print(f"внутри дня −{thr}%:", len(rows) - n0, flush=True)
    R = pd.DataFrame(rows); R["год"] = YR
    def fnd(r):
        e = int(r["вход"]); day = int(pd.Timestamp(r["день"], tz="UTC").timestamp() * 1000); end = day + 6 * D
        if r["r"] <= -40:
            k = K[r["монета"]]; w = k[(k.t >= e) & (k.t < end)]; end = int(w.t[w.h >= w.o.iloc[0] * 1.4].iloc[0]) + H
        f = funding(r["монета"], e, end)
        return 0.0 if f is None else float(f[(f.t > e + 60_000) & (f.t <= end)].r.sum() * 100)
    with ThreadPoolExecutor(10) as ex: R["фандинг"] = list(ex.map(fnd, R.to_dict("records")))
    # выход в 00:00, если день закрылся выше −20% (падение не подтвердилось); иначе держим как обычно
    def mid(r):
        e = int(r["вход"]); d1 = int(pd.Timestamp(r["день"], tz="UTC").timestamp() * 1000) + D
        if r["день закрылся ≤ −20%"] or e >= d1: return np.nan
        k = K[r["монета"]]; w = k[(k.t >= e) & (k.t < d1)]; en = w.o.iloc[0]
        if (w.h >= en * 1.4).any(): return np.nan
        f = funding(r["монета"], e, d1)
        x = (1 - w.c.iloc[-1] / en) * 100 - 0.1
        return x + (0.0 if f is None else float(f[(f.t > e + 60_000) & (f.t <= d1)].r.sum() * 100))
    with ThreadPoolExecutor(10) as ex: R["выход00"] = list(ex.map(mid, R.to_dict("records")))
    R["net"] = R.r + R["фандинг"]; R["net00"] = R["выход00"].fillna(R["net"]); R.to_csv(f"{OUT}/t{YR}.csv", index=False); print(R.groupby(["вариант", "фильтр"]).net.agg(["size", "mean"]))


if __name__ == "__main__":
    main()
