"""
Шорт по новостям: входить ВНУТРИ дня, как только монета упала на 20%, а не ждать 00:00 UTC (вопрос 22.12, TAC −39%).
2026 (январь — ноябрь), все USDT-перпы Binance, часовые свечи. Новости — посты 11 TG-каналов с точным временем
  (results/news_hist/tg_*.csv.gz), упоминание монеты — те же шаблоны, что у живого детектора (server/news_watch.pattern).
ВАРИАНТЫ (у всех стоп +40% от входа, выход в 00:00 UTC на 5-й день после дня падения — как у живого бота):
  «как сейчас» — день закрылся ≥ 20% ниже открытия дня, есть упоминание в [начало дня − 24 ч, конец дня), вход 00:00;
  «внутри дня −20%» — первый час дня, который закрылся ≥ 20% ниже открытия дня, И к концу этого часа есть упоминание
     (с начала дня − 24 ч); если новость пришла позже, а цена ещё ниже −20% — вход по часу новости. Вход — открытие
     следующего часа. Сюда попадают и дни, которые к вечеру отскочили (их нет в «как сейчас»).
  «внутри дня −30%» — то же с порогом −30%.
Общие фильтры живого бота: не день общего обвала (BTC с открытия дня ≤ −5% или медиана монет ≤ −5% и монета упала
  не больше чем в 3 раза сильнее), не делистинг (анонс Binance с монетой ±3 дня), без TradFi. Комиссия 0,1%; фандинг не учтён.
"""
import datetime as dt
import glob
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

sys.path.insert(0, "server")
import history as Hst
import levtier as LT

src = open("server/news_watch.py", encoding="utf-8").read()
ns = {"re": re}
for name in ("COMMON", "WORDS"):
    m = re.search(rf'^{name} = set\(""".*?"""\.split\(\)\)', src, re.S | re.M)
    exec(m.group(0), ns)
exec(re.search(r"^def base\(sym\):.*?\n(?=\n\n)", src, re.S | re.M).group(0), ns)
exec(re.search(r"^def pattern\(b, nm\):.*?return re\.compile\(\"\|\"\.join\(ps\)\)", src, re.S | re.M).group(0), ns)
base, pattern = ns["base"], ns["pattern"]

OUT = "results/news_hist"
D, H = 86400_000, 3600_000


def main():
    T = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/tg_*.csv.gz")], ignore_index=True)
    T["t"] = pd.to_datetime(T["ts"], utc=True, format="mixed").map(lambda x: int(x.timestamp() * 1000))
    T = T[(T.t >= pd.Timestamp("2025-12-30", tz="UTC").timestamp() * 1000)].sort_values("t").reset_index(drop=True)
    T["txt"] = [str(x) if isinstance(x, str) else "" for x in T["title"]]
    print("постов", len(T), flush=True)
    tt, txt = T.t.to_numpy(), T.txt.to_numpy()
    deli = T[T.src.str.contains("binance") & T.txt.str.contains("delist|Delist|下架")]
    try:
        import tradfi
        tf = set(tradfi.TRADFI)
    except Exception:  # noqa: BLE001
        tf = set()
    names = {}
    try:
        import news_hist
        names = news_hist.names()
    except Exception:  # noqa: BLE001
        pass
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tf and s != "USDCUSDT"]

    def load(s):
        try:
            return s, LT.hours(s, pd.Timestamp("2025-12-31"), pd.Timestamp("2026-12-06"))
        except Exception:  # noqa: BLE001
            return s, None
    with ThreadPoolExecutor(16) as ex:
        K = {s: k for s, k in ex.map(load, syms) if k is not None and len(k) > 100}
    print("монет", len(K), flush=True)
    # рынок по часам: BTC и медиана монет с открытия дня
    day_open = {}
    for s, k in K.items():
        k["day"] = (k.t // D) * D
        k["dopen"] = k.groupby("day").o.transform("first")
        k["dchg"] = (k.c / k.dopen - 1) * 100
    allc = pd.concat([k.set_index("t")["dchg"].rename(s) for s, k in K.items()], axis=1)
    med = allc.median(axis=1); btc = allc["BTCUSDT"] if "BTCUSDT" in allc else med

    def mentioned(s, a, b):
        i, j = np.searchsorted(tt, a), np.searchsorted(tt, b)
        if j <= i:
            return None
        p = pattern(base(s), names)
        for x in range(i, j):
            if isinstance(txt[x], str) and p.search(txt[x]):
                return int(tt[x])
        return None

    def is_delist(s, t):
        b = base(s)
        w = deli[(deli.t >= t - 3 * D) & (deli.t <= t + 3 * D)]
        return any(re.search(rf"\b{re.escape(b)}\b", x) for x in w.txt)

    def trade(k, i, day):
        en = k.o[i]; end = day + D + 5 * D
        w = k[(k.t >= k.t[i]) & (k.t < end)]
        hit = np.nonzero(w.h.to_numpy() >= en * 1.4)[0]
        if len(hit):
            return -40 - 0.1
        return (1 - w.c.iloc[-1] / en) * 100 - 0.1

    rows = []
    for s, k in K.items():
        if s == "BTCUSDT":
            continue
        k = k.reset_index(drop=True)
        for day, g in k.groupby("day"):
            if day < pd.Timestamp("2026-01-01", tz="UTC").timestamp() * 1000 or day >= pd.Timestamp("2026-12-01", tz="UTC").timestamp() * 1000:
                continue
            if g.dchg.min() > -20:
                continue
            def crash(t, chg):
                b, m = btc.get(t, 0), med.get(t, 0)
                return (b <= -5 or m <= -5) and chg > 3 * min(b, m)
            if is_delist(s, day):
                continue
            # как сейчас
            last = g.iloc[-1]
            if last.dchg <= -20 and not crash(last.t, last.dchg) and mentioned(s, day - D, day + D):
                i = int(np.searchsorted(k.t.to_numpy(), day + D))
                if i < len(k) and k.t[i] == day + D:
                    rows.append({"монета": s, "день": pd.Timestamp(day, unit="ms").date(), "вариант": "как сейчас (00:00)",
                                 "падение на входе %": (k.o[i] / g.o.iloc[0] - 1) * 100, "r": trade(k, i, day)})
            for thr in (20, 30):
                for _, h in g.iterrows():
                    if h.dchg > -thr or crash(h.t, h.dchg):
                        continue
                    m = mentioned(s, day - D, h.t + H)
                    if m is None:
                        continue
                    i = int(np.searchsorted(k.t.to_numpy(), h.t + H))
                    if i >= len(k) or k.t[i] >= day + D + 5 * D:
                        break
                    rows.append({"монета": s, "день": pd.Timestamp(day, unit="ms").date(), "вариант": f"внутри дня −{thr}%",
                                 "падение на входе %": (k.o[i] / g.o.iloc[0] - 1) * 100, "r": trade(k, i, day),
                                 "день закрылся ≤ −20%": bool(last.dchg <= -20)})
                    break
    R = pd.DataFrame(rows)
    R.to_csv(f"{OUT}/intraday_trades.csv", index=False)
    L = ["# Шорт по новостям: вход внутри дня", "", __doc__.strip(), ""]
    g = R.groupby("вариант").agg(сделок=("r", "size"), средняя=("r", "mean"), медиана=("r", "median"),
                                 в_плюсе=("r", lambda x: (x > 0).mean() * 100), стопов=("r", lambda x: (x <= -40).mean() * 100),
                                 падение_на_входе=("падение на входе %", "median")).round(2)
    L += [g.to_markdown(), ""]
    for v in ("внутри дня −20%", "внутри дня −30%"):
        x = R[R["вариант"] == v]
        if len(x):
            t = x.groupby("день закрылся ≤ −20%")["r"].agg(["size", "mean"]).round(2)
            L += [f"{v}: по тому, закрылся ли день ≤ −20%", "", t.to_markdown(), ""]
    R["мес"] = pd.to_datetime(R["день"]).dt.month
    L += ["## По месяцам (средняя сделка %)", "", R.pivot_table(index="мес", columns="вариант", values="r", aggfunc="mean").round(1).to_markdown()]
    open(f"{OUT}/intraday.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
