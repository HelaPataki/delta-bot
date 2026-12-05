"""
«4% в день при x2»: дают ли сигналы наших 4 стратегий быстрый ход цены на 2%+? Идея Анастасии 05.12.2026.

Берём те же сигналы 2026 года, что в combo2026 (шорт фандинг/OI, лонг дельта, L3, листинг-шорт),
и по 1h-свечам фьючерса смотрим, что цена делала ПОСЛЕ входа (в сторону сделки):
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
        rows.append(("шорт", r.symbol, int(r.entry_time), -1, r.entry, r.pnl_pct + r.funding_pct - 0.1))
    l = pd.read_csv("results/long_sim/oi_sim_trades.csv.gz")
    l = l[(l.rr == 4.0) & (l.hold_h == 240)]
    for r in l.itertuples():
        rows.append(("лонг", r.symbol, int(r.entry_time), 1, r.entry, r.pnl_pct + r.funding_pct - 0.1))
    q = pd.read_csv("results/l3_hourly/trades.csv.gz")
    q = q[(q["тейк/стоп"] == "20/10") & q["капа $M"].between(10, 2000)]
    for _, r in q.iterrows():
        rows.append(("L3", r["монета"], int(r["вход"]), 1, np.nan, r["pnl %"]))
    a = pd.read_csv("results/listing_sim/trades.csv.gz")
    a = a[(a["вход через, д"] == 30) & (a["оборот 24ч до входа $"] >= 50e6)].dropna(subset=["стоп30/тейк20"])
    for _, r in a.iterrows():
        rows.append(("листинг", r["symbol"], int(r["t"]), -1, np.nan, r["стоп30/тейк20"]))
    d = pd.DataFrame(rows, columns=["стратегия", "монета", "вход", "сторона", "цена входа", "родной итог %"])
    d = d[d["вход"] >= T0].drop_duplicates(["стратегия", "монета", "вход"]).reset_index(drop=True)
    return d


# ---------------- свечи ----------------
def k1h(sym):
    """1h-свечи фьючерса с D0: месячные архивы, для текущего/прошлого месяца — дневные."""
    today = dt.datetime.now(dt.timezone.utc).date()
    this_month = dt.date(today.year, today.month, 1)
    parts = []
    for m in Hst.months(D0, today):
        f = None
        if m < this_month:
            f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/1h/{sym}-1h-{m:%Y-%m}.zip")
        if f is not None:
            parts.append(f)
            continue
        d = m
        while d < today and d < (m + dt.timedelta(days=32)).replace(day=1):
            g = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip")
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
    """Возвращает dict с метриками хода после входа или None, если свечей не хватает."""
    t = k.open_time.to_numpy().astype("int64")
    i = int(np.searchsorted(t, t_in, side="right")) - 1      # свеча, в которой вход
    if i < 0 or i + 4 > len(t):
        return None
    o, h, l, c = (k[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    e = o[i] if t[i] == t_in else c[i]
    if px == px and px > 0 and abs(px / e - 1) < 0.2:                    # цена входа из теста, если она правдоподобна
        e = px
    n = min(len(t), i + max(HORIZ) + 1)
    fav = (h[i:n] / e - 1) * 100 if side > 0 else (1 - l[i:n] / e) * 100     # в нашу сторону
    adv = (1 - l[i:n] / e) * 100 if side > 0 else (h[i:n] / e - 1) * 100     # против нас
    fav_ok = fav.copy()
    fav_ok[0] = 0.0                                                          # в свече входа ход не засчитываем
    res = {"цена входа": e, "свечей": n - i}
    for hz in HORIZ:
        res[f"макс ход {hz}ч %"] = float(np.max(fav_ok[: hz + 1])) if n - i > hz else np.nan
    for m in MOVES:
        j = np.where(fav_ok >= m)[0]
        j = j[j <= max(HORIZ)]
        res[f"до +{m}% часов"] = float(j[0]) if len(j) else np.nan
        res[f"против до +{m}% %"] = float(np.max(adv[: j[0] + 1])) if len(j) else np.nan
    for hold in HOLDS:
        if n - i <= hold:
            continue
        for tk in TAKES:
            for st in STOPS:
                r = None
                for k_ in range(hold + 1):
                    if adv[k_] >= st:
                        r = -st
                        break
                    if k_ > 0 and fav[k_] >= tk:
                        r = tk
                        break
                if r is None:
                    last = c[i + hold]
                    r = side * (last / e - 1) * 100
                res[f"т{tk}/с{st}/{hold}ч"] = r - FEE
    return res


def coin(args):
    sym, g = args
    try:
        k = k1h(sym)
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


# ---------------- депозит по дням ----------------
def daily(d, col):
    """% депозита по дню входа (Киев): позиция = депозит/SLOTS × LEV, не больше SLOTS сделок за день
    (первые по времени), без сложного процента — чтобы видеть «сколько % в день»."""
    x = d.dropna(subset=[col]).sort_values("вход").copy()
    x["день"] = pd.to_datetime(x["вход"], unit="ms", utc=True).dt.tz_convert(Hst.KYIV).dt.date
    x = x.groupby("день").head(SLOTS)
    x["деп %"] = x[col] * LEV / SLOTS
    g = x.groupby("день")["деп %"].sum()
    days = pd.date_range("2026-01-01", pd.Timestamp(x["вход"].max(), unit="ms").normalize(), freq="D")
    g = g.reindex(days.date, fill_value=0.0)
    eq = float(np.prod(1 + g.to_numpy() / 100) * 100)
    return {"сделок": len(x), "дней": len(g), "дней со сделками": int((x.groupby("день").size() > 0).sum()),
            "средний % в день": round(g.mean(), 2), "дней ≥ +4%": f"{(g >= 4).mean() * 100:.0f}%",
            "дней ≤ −4%": f"{(g <= -4).mean() * 100:.0f}%", "$100 → $": round(eq, 0),
            "худший день %": round(g.min(), 1)}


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
         "и смотрим по 1h-свечам, что цена делала после входа. «+2%» — всегда в сторону сделки (для шорта — падение).",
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

    L += ["## 3. Депозит: 2 слота по ½, плечо x2, по дням (без сложного процента в «% в день»)", "",
          "Не больше 2 сделок за день (первые по времени, любые стратегии). Все на x2 (листинг в боте x1 — здесь тоже x2).",
          "«$100 → $» — со сложным процентом, грубо (сделки дня считаются закрытыми в тот же день).", ""]
    rows = [{"выходы": "родные (как в ботах)", **daily(d, "родной итог %")}]
    best = []
    for hold in HOLDS:
        for tk in TAKES:
            for st in STOPS:
                col = f"т{tk}/с{st}/{hold}ч"
                if col in d:
                    best.append((d[col].mean(), col))
    for _, col in sorted(best, reverse=True)[:6]:
        rows.append({"выходы": col.replace("т", "тейк ").replace("/с", " / стоп ").replace("/", " / "),
                     **daily(d, col)})
    L += [pd.DataFrame(rows).to_markdown(index=False), ""]
    L += ["Если «дней ≥ +4%» мало, а лучший «быстрый» вариант не обгоняет родные выходы — цель «4% каждый день»",
          "наши сигналы не дают, и правильнее мерить результат за месяц.", ""]
    with open(f"{OUT}/quick2_summary.md", "w") as f:
        f.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
