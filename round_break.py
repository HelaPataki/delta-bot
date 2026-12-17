"""Идея Анастасии 17.12.2026: биткоин закрепился выше круглой цифры → лонг монет, где над ценой много шортистов.

СИГНАЛ: 4-часовая свеча BTCUSDT (фьючерс) закрылась выше уровня L, кратного $1000, а предыдущая — ниже L.
  Контроль: то же для уровней ...500 («некруглые»). Отдельно помечаем L кратные $5000 и «свежие» пробои
  (последние 7 дней все 4-ч закрытия ниже L).
МОНЕТЫ: все USDT-перпетуалы (без акций/сырья), торгуются ≥ 14 дней, оборот за 24 ч ≥ $5 млн.
«МНОГО ШОРТИСТОВ» (≥ 2 из 3): L/S по счетам < 0,9; сумма фандинга за 24 ч < 0; OI за 3 дня ≥ +10% при цене за 3 дня ≤ 0.
ВХОД: открытие следующей часовой свечи после закрытия 4-ч свечи BTC (= момент закрытия). Комиссия 0,1%.
ВЫХОДЫ: через 12 / 24 / 72 ч; стоп 5 / 8 и тейк 10 / 20 при сроке 24 / 72 ч (по часовым high/low, стоп первым).
ГЛАВНОЕ — сравнения: шортовые монеты против остальных в тот же момент; круглые уровни против «...500».
Режимы: MODE=prep (сигналы BTC + список монет), шарды SHARD/NSHARDS, MODE=combine (сводка).
"""
import datetime as dt
import json
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL
import tradfi
from spot_listing2 import funding

DIR = "results/round_break"
H = 3600 * 1000
START = dt.date(2023, 1, 1)
FEE = 0.1
EXITS = [(None, None, 12), (None, None, 24), (None, None, 72)] + \
        [(s, t, h) for h in (24, 72) for s in (5, 8) for t in (10, 20)] + [(5, None, 72), (8, None, 72)]


def ename(s, t, h):
    return f"с{s or 0} т{t or 0} {h}ч"


def klines(sym, interval):
    today = dt.datetime.now(dt.timezone.utc).date()
    this = dt.date(today.year, today.month, 1)
    urls = [f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/{interval}/{sym}-{interval}-{m:%Y-%m}.zip"
            for m in Hst.months(START, this) if m < this]
    d = this
    while d < today:
        urls.append(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/{interval}/{sym}-{interval}-{d:%Y-%m-%d}.zip")
        d += dt.timedelta(days=1)

    def one(u):
        r = Hst.get(u)
        return Hst.read_zip(r.content) if r is not None and r.status_code == 200 else None
    with ThreadPoolExecutor(6) as ex:
        fr = [x for x in ex.map(one, urls) if x is not None]
    if not fr:
        return None
    return pd.concat(fr).drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def prep():
    os.makedirs(DIR, exist_ok=True)
    b = klines("BTCUSDT", "4h")
    c = b.close.to_numpy()
    ev = []
    for i in range(43, len(b)):
        lo, hi = c[i - 1], c[i]
        if hi <= lo:
            continue
        for L in range(int(lo // 500 + 1) * 500, int(hi // 500) * 500 + 1, 500):
            if not (lo < L < hi):
                continue
            ev.append({"t": int(b.open_time[i]) + 4 * H, "уровень": L, "круглый": L % 1000 == 0, "x5000": L % 5000 == 0,
                       "свежий": bool((c[i - 43:i - 1] < L).all()), "btc ход %": round((hi / lo - 1) * 100, 2)})
    e = pd.DataFrame(ev)
    # одна 4-ч свеча — одно событие: берём «самый круглый» уровень
    e["rank"] = e["x5000"] * 2 + e["круглый"]
    e = e.sort_values(["t", "rank"], ascending=[True, False]).drop_duplicates("t").drop(columns="rank")
    e.to_csv(f"{DIR}/btc_events.csv", index=False)
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and s not in ("BTCUSDT", "BTCDOMUSDT")]
    json.dump(syms, open(f"{DIR}/universe.json", "w"))
    print(len(e), "событий;", e.groupby("круглый").size().to_dict(), "; монет", len(syms))


def shard():
    k, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"])
    ev = pd.read_csv(f"{DIR}/btc_events.csv")
    syms = json.load(open(f"{DIR}/universe.json"))[k::n]
    rows = []
    for sym in syms:
        try:
            rows += coin(sym, ev)
        except Exception as e:  # noqa: BLE001
            print(sym, "ошибка", e)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/rows{k}.csv.gz", index=False)


def coin(sym, ev):
    k = klines(sym, "1h")
    if k is None or len(k) < 24 * 20:
        return []
    ot = k.open_time.to_numpy().astype("int64")
    o, h, l, c = (k[x].to_numpy() for x in ("open", "high", "low", "close"))
    qv = k.quote_volume.to_numpy()
    first = ot[0]
    cand = []
    for e in ev.itertuples(index=False):
        i = np.searchsorted(ot, e.t)
        if i >= len(ot) or ot[i] != e.t or e.t - first < 14 * 24 * H or i < 72:
            continue
        if qv[i - 24:i].sum() < 5e6:
            continue
        cand.append((e, i))
    if not cand:
        return []
    days = set()
    for e, _ in cand:
        d = dt.datetime.fromtimestamp(e.t / 1000, dt.timezone.utc).date()
        days |= {d, d - dt.timedelta(days=1), d - dt.timedelta(days=3)}
    met = PL.metrics(sym, days)
    f = funding(sym, int(cand[0][0].t - 2 * 24 * H), int(cand[-1][0].t + H))
    out = []
    for e, i in cand:
        ls = oi = oi3 = None
        if met is not None:
            m = met[met.t <= e.t]
            if len(m) and e.t - m.t.iloc[-1] <= 2 * H:
                ls, oi = m.glob.iloc[-1], m.oi.iloc[-1]
            m3 = met[met.t <= e.t - 72 * H]
            if len(m3) and e.t - 72 * H - m3.t.iloc[-1] <= 2 * H:
                oi3 = m3.oi.iloc[-1]
        f24 = None
        if f is not None:
            x = f[(f.t > e.t - 24 * H) & (f.t <= e.t)]
            f24 = x.r.sum() * 100 if len(x) else None
        entry = o[i]
        r = {"t": e.t, "монета": sym, "уровень": e.уровень, "круглый": e.круглый, "x5000": e.x5000, "свежий": e.свежий,
             "L/S": ls, "фандинг 24ч %": f24, "OI 3д %": (oi / oi3 - 1) * 100 if oi and oi3 else None,
             "цена 3д %": (c[i - 1] / c[i - 72] - 1) * 100, "цена 24ч %": (c[i - 1] / c[i - 24] - 1) * 100}
        for s, t, hh in EXITS:
            j1 = min(i + hh, len(ot))
            if j1 - i < hh:
                r[ename(s, t, hh)] = None
                continue
            res = (c[j1 - 1] / entry - 1) * 100
            for j in range(i, j1):
                if s and l[j] <= entry * (1 - s / 100):
                    res = -s
                    break
                if t and h[j] >= entry * (1 + t / 100):
                    res = t
                    break
            r[ename(s, t, hh)] = round(res - FEE, 3)
        out.append(r)
    return out


def combine():
    d = pd.concat([pd.read_csv(os.path.join(f"{DIR}/parts", x)) for x in os.listdir(f"{DIR}/parts")], ignore_index=True)
    d.to_csv(f"{DIR}/rows.csv.gz", index=False)
    c1 = d["L/S"] < 0.9
    c2 = d["фандинг 24ч %"] < 0
    c3 = (d["OI 3д %"] >= 10) & (d["цена 3д %"] <= 0)
    d["признаков"] = c1.astype(int) + c2.astype(int) + c3.astype(int)
    d["шорты"] = d["признаков"] >= 2
    d["полугодие"] = pd.to_datetime(d.t, unit="ms").dt.year.astype(str) + "-H" + \
        ((pd.to_datetime(d.t, unit="ms").dt.month > 6) + 1).astype(str)
    cols = [ename(*x) for x in EXITS]

    def tab(g):
        a = g[cols].mean().round(2)
        a["сделок"] = len(g)
        a["событий"] = g.t.nunique()
        a["в плюсе 24ч %"] = round((g[ename(None, None, 24)] > 0).mean() * 100)
        return a
    L = ["# Пробой круглой цифры BTC → лонг монет с перекосом в шорты", "", __doc__.strip(), "",
         "Числа — средний результат сделки в % (комиссия вычтена), без плеча.", ""]
    grp = {"круглый, шорты": d.круглый & d.шорты, "круглый, остальные": d.круглый & ~d.шорты,
           "...500, шорты": ~d.круглый & d.шорты, "...500, остальные": ~d.круглый & ~d.шорты,
           "x5000, шорты": d.x5000 & d.шорты, "x5000, остальные": d.x5000 & ~d.шорты,
           "свежий круглый, шорты": d.круглый & d.свежий & d.шорты, "свежий круглый, остальные": d.круглый & d.свежий & ~d.шорты,
           "круглый, все 3 признака": d.круглый & (d["признаков"] == 3)}
    L += ["## Все годы", "", pd.DataFrame({k: tab(d[m]) for k, m in grp.items()}).T.to_markdown(), ""]
    L += ["## По полугодиям: 24 ч и 72 ч без стопа", ""]
    for col in (ename(None, None, 24), ename(None, None, 72)):
        t = d.groupby(["полугодие", d.круглый.map({True: "круглый", False: "...500"}),
                       d.шорты.map({True: "шорты", False: "остальные"})])[col].mean().unstack([1, 2]).round(2)
        L += [f"### {col}", "", t.to_markdown(), ""]
    n = d.groupby("полугодие").t.nunique()
    L += ["Событий (4-ч свечей с пробоем) по полугодиям:", "", n.to_markdown(), ""]
    # разница «шорты − остальные» в одном и том же событии (чистый эффект перекоса, без беты рынка)
    col = ename(None, None, 24)
    pe = d.groupby(["t", "шорты"])[col].mean().unstack().dropna()
    pe = pe.join(d.groupby("t").круглый.first())
    pe["разница"] = pe[True] - pe[False]
    L += ["## Внутри одного события: шортовые минус остальные, 24 ч", "",
          pe.groupby("круглый")["разница"].agg(["count", "mean", "median", lambda x: (x > 0).mean() * 100]).round(2)
          .rename(columns={"<lambda_0>": "% событий, где шортовые лучше"}).to_markdown(), ""]
    open(f"{DIR}/round_break_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE", ""), shard)()
