"""
Состояние всего рынка фьючерсов и результат L3 (идея Анастасии после плохого ноября 2026).
Вопрос: что было общего у рынка (и у самой монеты) в периоды, когда лонги L3 уходили в стоп,
и можно ли было заранее понять «сейчас в лонг не лезть».

Шаг 1 (MODE=shard): по каждому USDT-перпетуалу (без TradFi) дневные свечи с 2022-09 и признаки на закрытие дня:
  выше MA20 / MA50, доходность 7 и 30 дней, просадка от хая 90 дней, дней с хая 90 дней,
  сегодня новый минимум 30 дней, рост до хая (хай 90д / лоу 90д), оборот 7д к обороту 30д.
Шаг 2 (MODE=combine): «ширина» рынка по дням (доля монет выше MA20 / MA50, доля на минимуме 30д,
  медианная доходность 7 / 30 дней, доля монет −50% и больше от хая 90д, BTC 30д и выше MA50)
  + сделки L3 (тейк 20 / стоп 10, капа $10M–2B, 2023–2026 из прогонов l3_hourly и живые из l3_signals.csv).
  Для сделки берутся признаки ЗАКРЫТОГО дня перед входом (без заглядывания вперёд).
Итог: результат L3 по корзинам каждого признака и по месяцам; рынок в октябре–ноябре 2026 против обычного.
"""

import datetime as dt
import glob
import os

import numpy as np
import pandas as pd

import sleep_pump as SP  # noqa: E402  (kl1d: дневные свечи с запасным чтением прошлого месяца)
import history as Hst  # noqa: E402
import tradfi  # noqa: E402

Hst.START = "2022-09-01"
DIR = "results/market_regime"
D = 24 * 3600 * 1000
FROM = pd.Timestamp("2022-12-15").value // 10**6


def feats(sym):
    k = SP.kl1d(sym)
    if k is None or len(k) < 60:
        return None
    k = k[k.open_time >= pd.Timestamp("2022-09-01").value // 10**6].reset_index(drop=True)
    if len(k) < 60:
        return None
    h, l, c, qv = (k[x].astype(float) for x in ("high", "low", "close", "quote_volume"))
    hi90 = h.rolling(90, min_periods=30).max()
    lo90 = l.rolling(90, min_periods=30).min()
    idx = np.arange(len(k))
    last_hi = pd.Series(np.where(h >= hi90, idx, np.nan)).ffill()
    x = pd.DataFrame({
        "symbol": sym, "t": k.open_time.astype("int64"),
        "выше MA20": (c > c.rolling(20).mean()).astype(float), "выше MA50": (c > c.rolling(50).mean()).astype(float),
        "7д %": (c / c.shift(7) - 1) * 100, "30д %": (c / c.shift(30) - 1) * 100,
        "от хая 90д %": (c / hi90 - 1) * 100, "дней с хая 90д": idx - last_hi,
        "новый лоу 30д": (l <= l.rolling(30, min_periods=20).min()).astype(float),
        "хай/лоу 90д": hi90 / lo90, "оборот 7д / 30д": qv.rolling(7).mean() / qv.rolling(30).mean(),
    })
    x.loc[c.rolling(50).count() < 50, "выше MA50"] = np.nan
    return x[x.t >= FROM]


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and s.endswith("USDT")
            and not s.startswith(("BTCDOM", "USDC"))][k_::n_]
    out = []
    for n, s in enumerate(syms):
        try:
            f = feats(s)
            if f is not None:
                out.append(f)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 20 == 0:
            print(f"{n}/{len(syms)} {s}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.concat(out).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def l3_trades():
    fr = []
    for f in ("results/l3_hourly/trades.csv.gz", "results/l3_hourly_2023/trades.csv.gz"):
        q = pd.read_csv(f)
        q = q[(q["тейк/стоп"] == "20/10") & q["капа $M"].between(10, 2000)]
        fr.append(q[["монета", "вход", "pnl %"]].assign(источник="история"))
    q = pd.concat(fr).drop_duplicates(["монета", "вход"])
    # живые сигналы: сигнал → ближайшее закрытие той же монеты
    s = pd.read_csv("l3_signals.csv")
    s["ts"] = pd.to_datetime("2026." + s["время (Киев)"].str.replace(", ", " "), format="%Y.%d.%m %H:%M") \
        .dt.tz_localize("Europe/Kyiv").dt.tz_convert("UTC")
    sig = s[s["событие"] == "сигнал"].drop_duplicates(["монета", "время (Киев)"])
    cl = s[s["событие"].isin(["стоп", "тейк", "время"])]
    live = []
    used = set()
    for _, r in sig.sort_values("ts").iterrows():
        c = cl[(cl["монета"] == r["монета"]) & (cl.ts > r.ts) & ~cl.index.isin(used)]
        if len(c):
            used.add(c.index[0])
            live.append({"монета": r["монета"], "вход": int(r.ts.value // 10**6),
                         "pnl %": float(c["итог %"].iloc[0]), "источник": "вживую"})
    q = pd.concat([q, pd.DataFrame(live)], ignore_index=True)
    q["день"] = (q["вход"] // D) * D - D          # закрытый день перед входом
    return q


def stat(x):
    return pd.Series({"сделок": len(x), "средний %": round(x["pnl %"].mean(), 2),
                      "в плюсе %": round((x["pnl %"] > 0).mean() * 100),
                      "сумма %": round(x["pnl %"].sum())})


def combine():
    P = pd.concat(pd.read_csv(f) for f in glob.glob(f"{DIR}/parts/p*.csv.gz"))
    for c in ("выше MA20", "выше MA50", "новый лоу 30д"):
        P[c] = pd.to_numeric(P[c].replace({"True": 1, "False": 0}), errors="coerce")
    g = P.groupby("t")
    M = pd.DataFrame({
        "монет": g.size(),
        "рынок: выше MA20 %": g["выше MA20"].mean() * 100,
        "рынок: выше MA50 %": g["выше MA50"].mean() * 100,
        "рынок: на лоу 30д %": g["новый лоу 30д"].mean() * 100,
        "рынок: медиана 7д %": g["7д %"].median(),
        "рынок: медиана 30д %": g["30д %"].median(),
        "рынок: −50% от хая 90д %": g["от хая 90д %"].apply(lambda v: (v <= -50).mean() * 100),
    })
    btc = P[P.symbol == "BTCUSDT"].set_index("t")
    M["BTC 30д %"] = btc["30д %"]
    M["BTC выше MA50"] = btc["выше MA50"]
    M = M[M["монет"] >= 50]
    M.round(2).to_csv(f"{DIR}/market_daily.csv.gz")

    q = l3_trades()
    q = q.merge(M, left_on="день", right_index=True, how="left")
    cf = P.rename(columns={"symbol": "монета", "t": "день"})
    cf = cf.rename(columns={c: "монета: " + c for c in cf.columns if c not in ("монета", "день")})
    q = q.merge(cf, on=["монета", "день"], how="left")
    q["дата"] = pd.to_datetime(q["вход"], unit="ms")
    q.to_csv(f"{DIR}/l3_with_regime.csv.gz", index=False)

    hist = q[q["источник"] == "история"]
    out = ["# Рынок целиком и результат L3 (тейк 20 / стоп 10)", "", __doc__.strip(), "",
           f"Сделок L3 на истории: {len(hist)} (2023–2026), вживую: {(q['источник'] == 'вживую').sum()}.", ""]
    bins = {
        "рынок: выше MA20 %": [0, 20, 30, 40, 50, 60, 100],
        "рынок: выше MA50 %": [0, 20, 30, 40, 50, 60, 100],
        "рынок: на лоу 30д %": [0, 2, 5, 10, 20, 100],
        "рынок: медиана 7д %": [-99, -10, -5, -2, 0, 2, 5, 99],
        "рынок: медиана 30д %": [-99, -20, -10, -5, 0, 5, 99],
        "рынок: −50% от хая 90д %": [0, 10, 20, 30, 40, 100],
        "BTC 30д %": [-99, -10, -5, 0, 5, 10, 99],
        "монета: от хая 90д %": [-100, -70, -50, -30, -15, 0.01],
        "монета: дней с хая 90д": [-1, 7, 14, 30, 60, 90],
        "монета: 30д %": [-100, -30, -15, 0, 15, 30, 1000],
        "монета: 7д %": [-100, -15, -5, 0, 5, 15, 1000],
        "монета: хай/лоу 90д": [1, 1.5, 2, 3, 5, 1000],
        "монета: оборот 7д / 30д": [0, 0.7, 1, 1.5, 2, 1000],
    }
    for col, b in bins.items():
        x = hist.dropna(subset=[col])
        x = x.assign(к=pd.cut(x[col], b))
        t = x.groupby("к", observed=True).apply(stat)
        for y in (2023, 2024, 2025, 2026):
            t[f"{y} ср %"] = x[x["дата"].dt.year == y].groupby("к", observed=True)["pnl %"].mean().round(1)
        out += [f"## {col}", "", t.to_markdown(), ""]
    for col in ("BTC выше MA50", "монета: выше MA50", "монета: выше MA20"):
        x = hist.dropna(subset=[col])
        out += [f"## {col}", "", x.groupby(col).apply(stat).to_markdown(), ""]

    hist = hist.assign(м=hist["дата"].dt.to_period("M"))
    mm = hist.groupby("м").apply(stat)
    Md = M.copy()
    Md["м"] = pd.to_datetime(Md.index, unit="ms").to_period("M")
    mk = Md.groupby("м")[["рынок: выше MA50 %", "рынок: медиана 30д %", "рынок: −50% от хая 90д %", "BTC 30д %"]] \
        .mean().round(1)
    out += ["## По месяцам: L3 и рынок (среднее за месяц)", "", mm.join(mk, how="outer").to_markdown(), ""]

    lv = q[q["источник"] == "вживую"]
    cols = ["монета", "дата", "pnl %", "рынок: выше MA50 %", "рынок: медиана 30д %", "рынок: −50% от хая 90д %",
            "BTC 30д %", "монета: от хая 90д %", "монета: дней с хая 90д", "монета: 30д %", "монета: выше MA50"]
    out += ["## Живые сделки L3 (ноябрь–декабрь 2026) и их признаки", "", lv[cols].round(1).to_markdown(index=False), ""]

    rec = M[M.index >= pd.Timestamp("2026-09-01").value // 10**6]
    rec = rec.assign(дата=pd.to_datetime(rec.index, unit="ms").date).set_index("дата")
    out += ["## Рынок по дням с сентября 2026", "",
            "Для сравнения медиана за 2023–2026: " + ", ".join(f"{c} {M[c].median():.1f}" for c in M.columns[1:7]), "",
            rec.iloc[:, 1:].round(1).to_markdown(), ""]
    with open(f"{DIR}/market_regime_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:60]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
