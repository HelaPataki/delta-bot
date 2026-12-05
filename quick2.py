"""
«4% в день при x2»: дают ли сигналы наших 4 стратегий быстрый ход цены на 2%+? Идея Анастасии 05.12.2026.

Берём те же сигналы 2026 года, что в combo2026 (шорт фандинг/OI, лонг дельта, L3, листинг-шорт),
и по 15m-свечам фьючерса смотрим, что цена делала ПОСЛЕ входа (в сторону сделки):
  1) дошла ли до +1 / +2 / +3 / +5% в нашу сторону за 4 / 12 / 24 / 72 ч и как быстро (медиана часов до +2%);
     сколько при этом успела уйти против нас (до момента +2%);
  2) «быстрые выходы»: тейк 1 / 2 / 3 / 4% против стопа 1 / 2 / 3 / 4,3%, держим до 24 или 72 ч.
     Если стоп и тейк в одной свече — считаем стоп. В свече входа тейк не засчитываем (порядок неизвестен).
     Комиссия 0,1% на круг;
  3) депозит: 2 слота, плечо x2 (позиция = ½ депозита × 2). Считаем по дням (день входа, Киев):
     средний % в день, доля дней с ≥ +4%, доля дней ≤ −4%, итог за год — родные выходы стратегий vs быстрые.
Новых сигналов не ищет, живых ботов не трогает. Один запуск, без шардов.
"""

import datetime as dt
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL

OUT = "results/quick2"
D0 = dt.date(2025, 12, 1)
T0 = pd.Timestamp("2026-01-01").value // 10**6
H = 3600 * 1000
FEE = 0.1
LEV, SLOTS = 2, 2
MOVES = (1, 2, 3, 5)
HORIZ = (4, 12, 24, 72)
TAKES = (1, 2, 3, 4)
STOPS = (1, 2, 3, 4.3)
HOLDS = (24, 72)


# ---------------- сигналы (как в combo2026) ----------------
def signals():
    rows = []
    s = pd.read_csv("results/oi_sim2/oi_sim_trades.csv.gz")
    s = s[s.G1 & (s.fund24 <= -0.2) & (s.oi_chg24 >= 60) & (s.rr == 1.8) & (s.hold_h == 24)]
    for r in s.itertuples():
        rows.append(("шорт", r.symbol, int(r.entry_time), -1, r.entry, r.pnl_pct + r.funding_pct - 0.1, int(r.exit_time)))
    l = pd.read_csv("results/long_sim/oi_sim_trades.csv.gz")
    l = l[(l.rr == 4.0) & (l.hold_h == 240)]
    for r in l.itertuples():
        rows.append(("лонг", r.symbol, int(r.entry_time), 1, r.entry, r.pnl_pct + r.funding_pct - 0.1, int(r.exit_time)))
    q = pd.read_csv("results/l3_hourly/trades.csv.gz")
    q = q[(q["тейк/стоп"] == "20/10") & q["капа $M"].between(10, 2000)]
    for _, r in q.iterrows():
        rows.append(("L3", r["монета"], int(r["вход"]), 1, np.nan, r["pnl %"], int(r["вход"] + r["часов"] * H)))
    a = pd.read_csv("results/listing_sim/trades.csv.gz")
    a = a[(a["вход через, д"] == 30) & (a["оборот 24ч до входа $"] >= 50e6)].dropna(subset=["стоп30/тейк20"])
    for _, r in a.iterrows():
        rows.append(("листинг", r["symbol"], int(r["t"]), -1, np.nan, r["стоп30/тейк20"],
                     int(r["t"] + r["стоп30/тейк20 часов"] * H)))
    d = pd.DataFrame(rows, columns=["стратегия", "монета", "вход", "сторона", "цена входа", "родной итог %", "родной выход"])
    d = d[d["вход"] >= T0].drop_duplicates(["стратегия", "монета", "вход"]).reset_index(drop=True)
    return d


# ---------------- свечи ----------------
Q = 4                                         # 15m-свечей в часе
M15 = 15 * 60 * 1000


def k15(sym):
    """15m-свечи фьючерса с D0: месячные архивы, для текущего/прошлого месяца — дневные."""
    today = dt.datetime.now(dt.timezone.utc).date()
    this_month = dt.date(today.year, today.month, 1)
    parts = []
    for m in Hst.months(D0, today):
        f = None
        if m < this_month:
            f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/15m/{sym}-15m-{m:%Y-%m}.zip")
        if f is not None:
            parts.append(f)
            continue
        d = m
        while d < today and d < (m + dt.timedelta(days=32)).replace(day=1):
            g = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/15m/{sym}-15m-{d:%Y-%m-%d}.zip")
            if g is not None:
                parts.append(g)
            d += dt.timedelta(days=1)
    if not parts:
        return None
    df = pd.concat(parts)
    df = df[pd.to_numeric(df.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
    df.columns = Hst.COLS
    return df.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


# ---------------- путь цены после входа ----------------
def path(k, t_in, side, px):
    """Метрики хода после входа по 15m-свечам. Вход ровно в начале свечи — эту свечу учитываем только для стопа
    (тейк в ней не засчитываем, порядок неизвестен); вход внутри свечи — начинаем со следующей."""
    t = k.open_time.to_numpy().astype("int64")
    i = int(np.searchsorted(t, t_in, side="right")) - 1
    if i < 0 or i + 4 * Q > len(t):
        return None
    o, h, l, c = (k[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    at_open = t[i] == t_in
    e = o[i] if at_open else c[i]
    if px == px and px > 0 and abs(px / e - 1) < 0.2:                    # цена входа из теста, если правдоподобна
        e = px
    if not at_open:
        i += 1
    n = min(len(t), i + max(HORIZ) * Q + 1)
    fav = (h[i:n] / e - 1) * 100 if side > 0 else (1 - l[i:n] / e) * 100     # в нашу сторону
    adv = (1 - l[i:n] / e) * 100 if side > 0 else (h[i:n] / e - 1) * 100     # против нас
    fav_ok = fav.copy()
    if at_open:
        fav_ok[0] = 0.0
    res = {"цена входа": e, "свечей 15m": n - i}
    for hz in HORIZ:
        res[f"макс ход {hz}ч %"] = float(np.max(fav_ok[: hz * Q])) if n - i >= hz * Q else np.nan
    for m in MOVES:
        j = np.where(fav_ok >= m)[0]
        res[f"до +{m}% часов"] = float((j[0] + 1) / Q) if len(j) else np.nan
        res[f"против до +{m}% %"] = float(max(0.0, np.max(adv[: j[0] + 1]))) if len(j) else np.nan
    for hold in HOLDS:
        if n - i < hold * Q:
            continue
        for tk in TAKES:
            for st in STOPS:
                r, kk = None, hold * Q - 1
                for k_ in range(hold * Q):
                    if adv[k_] >= st:
                        r, kk = -st, k_
                        break
                    if fav_ok[k_] >= tk:
                        r, kk = tk, k_
                        break
                if r is None:
                    r = side * (c[i + kk] / e - 1) * 100
                res[f"т{tk}/с{st}/{hold}ч"] = r - FEE
                res[f"т{tk}/с{st}/{hold}ч выход"] = int(t[i + kk]) + M15
    return res


def coin(args):
    sym, g = args
    try:
        k = k15(sym)
    except Exception as ex:                                   # сеть/архив — монету пропускаем
        print(sym, "ошибка", ex, flush=True)
        return []
    if k is None or len(k) < 10:
        return []
    out = []
    for idx, r in g.iterrows():
        p = path(k, r["вход"], r["сторона"], r["цена входа"])
        if p is not None:
            out.append({"idx": idx, **p})
    return out


# ---------------- депозит ----------------
def deposit(d, col, ex_col):
    """$100, SLOTS слотов по ½ × LEV, сложный процент. Слот занят до выхода сделки; одна монета — одна сделка.
    Сигналы по очереди; если слоты заняты — сигнал пропускаем."""
    x = d.dropna(subset=[col, ex_col]).sort_values("вход")
    eq, open_, busy, taken, peak, mdd, curve = 100.0, [], set(), 0, 100.0, 0.0, []

    def close_upto(tt):
        nonlocal eq, peak, mdd
        for o in sorted([o for o in open_ if o[0] <= tt]):
            eq += o[3] * LEV * o[2] / 100
            busy.discard(o[1])
            open_.remove(o)
            peak = max(peak, eq)
            mdd = max(mdd, (1 - eq / peak) * 100)
            curve.append((o[0], eq))

    for tt, sym, pnl, ex in zip(x["вход"], x["монета"], x[col], x[ex_col]):
        close_upto(tt)
        if len(open_) >= SLOTS or sym in busy or eq <= 1:
            continue
        open_.append((ex, sym, pnl, eq / SLOTS))
        busy.add(sym)
        taken += 1
    close_upto(10**15)
    cv = pd.DataFrame(curve, columns=["t", "eq"])
    cv["день"] = pd.to_datetime(cv.t, unit="ms", utc=True).dt.tz_convert(Hst.KYIV).dt.date
    de = cv.groupby("день").eq.last()
    days = pd.date_range("2026-01-01", pd.Timestamp(max(de.index)), freq="D").date
    de = de.reindex(days).ffill().fillna(100.0)
    dr = de.pct_change().fillna(de.iloc[0] / 100 - 1) * 100
    mon = de.groupby(pd.to_datetime(pd.Series(de.index)).dt.to_period("M").values).last()
    mret = mon.pct_change().fillna(mon.iloc[0] / 100 - 1) * 100
    return {"сделок": taken, "$100 → $": round(eq, 0), "средний % в день": round(dr.mean(), 2),
            "дней ≥ +4%": f"{(dr >= 4).mean() * 100:.0f}%", "дней ≤ −4%": f"{(dr <= -4).mean() * 100:.0f}%",
            "макс. просадка %": round(mdd, 1), "месяцев в плюсе": f"{(mret > 0).sum()} из {len(mret)}"}


def main():
    os.makedirs(OUT, exist_ok=True)
    d = signals()
    print("сигналов:", len(d), d["стратегия"].value_counts().to_dict(), flush=True)
    with ThreadPoolExecutor(8) as ex:
        res = [r for part in ex.map(coin, d.groupby("монета")) for r in part]
    p = pd.DataFrame(res).set_index("idx")
    d = d.drop(columns=["цена входа"]).join(p, how="inner")
    d.to_csv(f"{OUT}/quick2_signals.csv.gz", index=False)

    L = ["# Быстрые 2%: дают ли сигналы наших стратегий ход цены на 2%+ (2026)", "",
         "Вопрос: можно ли делать ~4% депозита в день при плече x2. Это значит поймать 2% хода цены на весь депозит",
         "(или по 2% в двух сделках по ½ депозита). Берём сигналы 2026 года всех 4 стратегий (как в combo2026)",
         "и смотрим по 15m-свечам, что цена делала после входа. «+2%» — всегда в сторону сделки (для шорта — падение).",
         "Свеча входа не засчитывается. Комиссия 0,1%. Живые боты не тронуты.", ""]
    L += ["## 1. Как часто и как быстро цена проходит +X% в нашу сторону", ""]
    rows = []
    for s, g in list(d.groupby("стратегия")) + [("ВСЕ", d)]:
        row = {"стратегия": s, "сигналов": len(g)}
        for m in MOVES:
            for hz in (4, 24, 72):
                row[f"+{m}% за {hz}ч"] = f"{(g[f'до +{m}% часов'] <= hz).mean() * 100:.0f}%"
        row["медиана часов до +2%"] = g["до +2% часов"].median()
        row["против до +2%, медиана %"] = round(g["против до +2% %"].median(), 1)
        rows.append(row)
    L += [pd.DataFrame(rows).to_markdown(index=False), ""]
    L += ["«против до +2%» — насколько цена успевала уйти против нас, прежде чем дала +2%. Отсюда видно, какой",
          "стоп нужен, чтобы не выбивало до тейка.", ""]

    L += ["## 2. Быстрые выходы: средний итог сделки, % цены (после комиссии)", ""]
    for hold in HOLDS:
        L += [f"### держим до {hold} ч", ""]
        rows = []
        for s, g in list(d.groupby("стратегия")) + [("ВСЕ", d)]:
            for tk in TAKES:
                row = {"стратегия": s, "тейк %": tk}
                for st in STOPS:
                    col = f"т{tk}/с{st}/{hold}ч"
                    if col in g:
                        v = g[col].dropna()
                        row[f"стоп {st}%: ср."] = round(v.mean(), 2)
                        row[f"стоп {st}%: тейк"] = f"{(v >= tk - FEE - 1e-9).mean() * 100:.0f}%"
                rows.append(row)
        L += [pd.DataFrame(rows).to_markdown(index=False), ""]
    L += ["Для сравнения — родные выходы стратегий (как в ботах), средний итог сделки, % цены: " +
          ", ".join(f"{s} {g['родной итог %'].mean():.2f}" for s, g in d.groupby("стратегия")), ""]

    L += ["## 3. Депозит $100: 2 слота по ½, плечо x2, сложный процент (слот занят до выхода сделки)", "",
          "Все стратегии вместе, сигналы по очереди; если оба слота заняты — пропуск. Все на x2",
          "(листинг в боте x1 — здесь тоже x2). «средний % в день» — по календарным дням, включая дни без сделок.", ""]
    rows = [{"выходы": "родные (как в ботах)", **deposit(d, "родной итог %", "родной выход")}]
    best = []
    for hold in HOLDS:
        for tk in TAKES:
            for st in STOPS:
                col = f"т{tk}/с{st}/{hold}ч"
                if col in d:
                    best.append((d[col].mean(), col))
    for _, col in sorted(best, reverse=True)[:6]:
        tk, st, hold = col.split("/")
        rows.append({"выходы": f"тейк {tk[1:]} / стоп {st[1:]} / до {hold}", **deposit(d, col, col + " выход")})
    L += [pd.DataFrame(rows).to_markdown(index=False), ""]
    L += ["Если «дней ≥ +4%» мало, а быстрые выходы не обгоняют родные — цель «4% каждый день»",
          "наши сигналы не дают, и правильнее мерить результат за месяц.", ""]
    with open(f"{OUT}/quick2_summary.md", "w") as f:
        f.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
