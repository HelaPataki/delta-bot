"""
Шорт по новостям: входить ВНУТРИ дня, как только монета упала на 20%, а не ждать 00:00 UTC (вопрос 22.12, TAC −39%).
Версия 2 — те же источники и правила, что в исходной проверке (news_hist.py: strat, вариант A):
  новости — 19 новостных сайтов (results/news_hist/articles.csv.gz) + 11 TG-каналов (tg_*.csv.gz);
  упоминание монеты — те же шаблоны (тикер в скобках / $ / XUSDT / тикер ≥ 3 букв не из COMMON / имя CoinGecko ≥ 5 букв);
  падение дня — закрытие к закрытию прошлого дня ≤ −20%; по монете не чаще раза в 3 дня;
  «весь рынок» отсеиваем (BTC или медиана монет ≤ −5% и монета упала меньше чем в 3 раза сильнее); делистинг рядом — отсеиваем.
ВРЕМЯ НОВОСТИ: у TG и у статей с точным временем — как есть; у статей с одной датой (без часа) считаем, что новость
  известна только с конца этой даты (для входа внутри дня её нельзя использовать в тот же день).
ВАРИАНТЫ (стоп +40% от входа, выход 00:00 UTC на 5-й день после дня падения, комиссия 0,1%, фандинг не учтён):
  «как сейчас (00:00)» — исходный вариант A из events.csv (должно совпасть с 157 сделками и ~+8,8%);
  «внутри дня −20%» — первый час дня, когда цена закрылась ≥ 20% ниже закрытия прошлого дня и к концу часа есть
     упоминание (с начала дня − 24 ч); вход — открытие следующего часа. Включает дни, которые к вечеру отскочили;
  «внутри дня −25%», «−30%» — то же с другим порогом.
"""
import glob
import re
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import levtier as LT

OUT = "results/news_hist"
D, H = 86400_000, 3600_000
Y0, Y1 = pd.Timestamp("2026-01-01", tz="UTC"), pd.Timestamp("2026-12-01", tz="UTC")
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
    files = [f"{OUT}/articles.csv.gz"] + sorted(glob.glob(f"{OUT}/tg_*.csv.gz"))
    A = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    A["ms"] = [int(x.timestamp() * 1000) for x in pd.to_datetime(A.ts, utc=True, format="mixed")]
    A["title"] = [x if isinstance(x, str) else "" for x in A.title]
    A["tg"] = A.src.astype(str).str.startswith("tg:")
    exact = A["tg"] | A["exact"].astype(str).str.lower().isin(["true", "1"])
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
            return s, LT.hours(s, pd.Timestamp("2025-12-30"), pd.Timestamp("2026-12-07"))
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
    ev = pd.read_csv(f"{OUT}/events.csv")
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
            rows.append({"монета": s, "день": e["дата"], "вариант": "как сейчас (00:00)",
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
                if g.dchg.min() > -thr or day - last < 3 * D:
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
                    rows.append({"монета": s, "день": pd.Timestamp(day, unit="ms").strftime("%Y-%m-%d"), "вариант": f"внутри дня −{thr}%",
                                 "падение на входе %": (k.o[i] / h["pc"] - 1) * 100, "r": trade(k, i, day),
                                 "день закрылся ≤ −20%": bool(g.dchg.iloc[-1] <= -20)})
                    last = day
                    break
        print(f"внутри дня −{thr}%:", len(rows) - n0, flush=True)
    R = pd.DataFrame(rows)
    R.to_csv(f"{OUT}/intraday_trades.csv", index=False)
    L = ["# Шорт по новостям: вход внутри дня (версия 2, исходные источники)", "", __doc__.strip(), ""]
    g = R.groupby("вариант").agg(сделок=("r", "size"), средняя=("r", "mean"), медиана=("r", "median"),
                                 в_плюсе=("r", lambda x: (x > 0).mean() * 100), стопов=("r", lambda x: (x <= -40).mean() * 100),
                                 падение_на_входе=("падение на входе %", "median")).round(2)
    L += [g.to_markdown(), ""]
    t = R[R["вариант"] != "как сейчас (00:00)"].groupby(["вариант", "день закрылся ≤ −20%"])["r"].agg(["size", "mean"]).round(2)
    L += ["## Внутри дня: отскочили к вечеру или нет", "", t.to_markdown(), ""]
    R["мес"] = pd.to_datetime(R["день"]).dt.month
    L += ["## По месяцам (средняя сделка %)", "", R.pivot_table(index="мес", columns="вариант", values="r", aggfunc="mean").round(1).to_markdown(), ""]
    for v, gg in R.groupby("вариант"):
        eq = peak = 100.0; dd = 0.0
        for _, x in gg.sort_values("день").groupby("день"):
            eq *= 1 + (2 / 16) * x.r.sum() / 100; peak = max(peak, eq); dd = max(dd, 1 - eq / peak)
        L.append(f"- {v}: $100 → ${eq:,.0f}, просадка {dd * 100:.0f}% (1/16 депозита ×2 на сделку, только эта стратегия)")
    open(f"{OUT}/intraday.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
