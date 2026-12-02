"""
«Уснувшие» монеты: что было ПОСЛЕ сигнала — в удачных и в провальных случаях (идея Анастасии).
Описательный разбор, не стратегия: смотрим путь от сигнала до пампа / до провала, чтобы найти,
по чему их можно было различить (потом любой найденный признак проверим только по данным, известным на момент входа).

События: первый день лучшего правила (цена ≤ +5% от минимума 90 дней, OI ≤ 30% от максимума 90 дней), 2025–26,
есть ликвидации Coinalyze (results/sleep_liq/sleep_liq_cands.csv.gz), после сигнала ≥ 90 дней данных.
Группа: «успех» — памп +50% за 90 дней БЕЗ падения на −40% до него; «провал» — сначала −40%; «середина» — остальное.
И «тихо» (за 60 дней до сигнала ликвидаций < $0,25M в сутки) / «мясорубка».

По дням от −30 до +90 относительно дня сигнала:
  цена (закрытие к цене входа), объём к медиане 30 дней до сигнала, OI к OI в день сигнала,
  толпа L/S (все аккаунты), топ-трейдеры L/S (позиции), фандинг по выплатам (раз в 4 или 8 часов — как у монеты):
  средняя, самая высокая и самая низкая выплата за день, %, и интервал выплат,
  ликвидации лонгов и шортов за день (Coinalyze, Binance), «перестали понижаться минимумы» (дней с последнего минимума 30 дней),
  своя карта ликвидаций (модель liq_map: позиции по OI, плечи 5–100x, сгорание при касании):
  шорты до +10% / +30% над ценой и лонги до −10% / −30% под ценой — в долях от OI.
Отдельно — состояние в день пампа (день максимума за 90 дней) и за 7 дней до него, и в день самого глубокого минимума.
MODE=shard (SHARD/NSHARDS) → MODE=combine.
"""

import datetime as dt
import glob
import math
import os
import time

import numpy as np
import pandas as pd
import requests

os.environ.setdefault("START", "2024-09-01")
import pump_funding as PF  # noqa: E402
import pump_life as PL  # noqa: E402

SRC = "results/sleep_liq/sleep_liq_cands.csv.gz"
OUT = "results/sleep_path"
KEY = os.environ.get("COINALYZE_KEY", "")
H, D = 3600 * 1000, 24 * 3600 * 1000
PRE, POST, WARM = 30, 90, 60
LEV = {5: 0.10, 10: 0.25, 20: 0.25, 25: 0.15, 50: 0.15, 100: 0.10}
MMR, STEP = 0.005, 0.0025
DECAY = 0.5 ** (1 / (14 * 24))


def events():
    c = pd.read_csv(SRC)
    for col in [x for x in c.columns if x.startswith(("памп", "−40", "делист"))]:
        c[col] = c[col].astype(str).str.lower().isin(["true", "1", "1.0"])
    sel = (c["цена к мин 90д %"] <= 5) & (c["OI / макс 90д"] <= 0.3) & c["ликв: макс за сутки $M"].notna()
    x = c[sel].sort_values(["symbol", "t"])
    gap = x.groupby("symbol").t.diff().fillna(1e18)
    x = x[(gap > 14 * D) & (x["дней данных"] >= POST)].copy()
    x["группа"] = np.where(x["−40 раньше пампа (90д)"], "провал", np.where(x["памп 50 (90д)"], "успех", "середина"))
    x["ликвидации до"] = np.where(x["ликв: макс за сутки $M"] < 0.25, "тихо", "мясорубка")
    return x.reset_index(drop=True)


def cz_liq(sym):
    for _ in range(8):
        time.sleep(20)                                  # 10 частей параллельно + живые боты на том же ключе
        try:
            r = requests.get("https://api.coinalyze.net/v1/liquidation-history", headers={"api_key": KEY}, timeout=60,
                             params={"symbols": f"{sym}_PERP.A", "interval": "daily", "convert_to_usd": "true",
                                     "from": int(pd.Timestamp("2024-09-01").timestamp()), "to": int(time.time())})
        except requests.RequestException:
            time.sleep(10)
            continue
        if r.status_code == 429:
            time.sleep(float(r.headers.get("Retry-After", 30)) + 2)
            continue
        if r.status_code != 200:
            return None
        j = r.json()
        if not j or not j[0].get("history"):
            return None
        h = pd.DataFrame(j[0]["history"]).rename(columns={"l": "ликв лонгов $", "s": "ликв шортов $"})
        h["t"] = h["t"].astype("int64") * 1000
        return h[["t", "ликв лонгов $", "ликв шортов $"]]
    return None


def path(sym, evs):
    t0 = int(evs.t.min()) - (PRE + WARM + 2) * D
    t1 = int(evs.t.max()) + (POST + 2) * D
    d0 = dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc).date()
    d1 = min(dt.datetime.fromtimestamp(t1 / 1000, dt.timezone.utc).date(), dt.date(2026, 11, 30))
    k = PL.klines_any("um", sym, d0, d1)
    if k is None or len(k) < 24 * 60:
        return []
    k = k.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)
    t = k.open_time.to_numpy(np.int64)
    o, h, l, c, v, qv = (k[x].to_numpy(float) for x in ("open", "high", "low", "close", "volume", "quote_volume"))
    days = set()
    d = d0
    while d <= d1:
        days.add(d)
        d += dt.timedelta(days=1)
    met = PL.metrics(sym, days)
    if met is None or not len(met):
        return []
    OI, GL, TP = PL.AsOf(met, "oi_usd"), PL.AsOf(met, "glob"), PL.AsOf(met, "top_pos")
    oi = np.array([OI.at(x + H, 2 * H) for x in t])
    f = PF.funding_full(sym)
    lq = cz_liq(sym)
    # --- своя карта ликвидаций по часам ---
    good = (h > 0) & (l > 0)
    lo_g = math.log(np.nanmin(l[good]) * 0.3)
    G = int((math.log(np.nanmax(h[good]) * 3) - lo_g) / STEP) + 2
    gi = lambda p: min(G - 1, max(0, int((math.log(p) - lo_g) / STEP)))  # noqa: E731
    longs, shorts = np.zeros(G), np.zeros(G)
    mapd = {}
    prev = np.nan
    for i in range(len(t)):
        if not good[i]:
            continue
        longs *= DECAY
        shorts *= DECAY
        shorts[:gi(h[i]) + 1] = 0
        longs[gi(l[i]):] = 0
        if np.isfinite(oi[i]) and np.isfinite(prev) and oi[i] > prev and v[i] > 0:
            p = qv[i] / v[i]
            add = oi[i] - prev
            for L, w in LEV.items():
                longs[gi(p * (1 - 1 / L + MMR))] += add * w
                shorts[gi(p * (1 + 1 / L - MMR))] += add * w
        if np.isfinite(oi[i]) and oi[i] > 0:
            for arr in (longs, shorts):
                s = arr.sum()
                if s > oi[i]:
                    arr *= oi[i] / s
            prev = oi[i]
        if (t[i] + H) % D == 0 and np.isfinite(oi[i]) and oi[i] > 0:          # закрытие дня
            px, ip = c[i], gi(c[i])
            mapd[int(t[i] + H)] = {
                "шорты до +10% / OI": shorts[ip + 1:gi(px * 1.10) + 1].sum() / oi[i],
                "шорты до +30% / OI": shorts[ip + 1:gi(px * 1.30) + 1].sum() / oi[i],
                "лонги до −10% / OI": longs[gi(px * 0.90):ip].sum() / oi[i],
                "лонги до −30% / OI": longs[gi(px * 0.70):ip].sum() / oi[i]}
    # --- дневные ряды ---
    kd = k.assign(day=(k.open_time // D) * D).groupby("day").agg(
        o=("open", "first"), h=("high", "max"), l=("low", "min"), c=("close", "last"), qv=("quote_volume", "sum"))
    rows = []
    for _, e in evs.iterrows():
        te = int(e.t)                                   # 00:00 дня входа = закрытие дня сигнала
        if te not in kd.index:
            continue
        entry = kd.loc[te, "o"]
        pre = kd[(kd.index >= te - PRE * D) & (kd.index < te)]
        vmed = pre.qv.median() if len(pre) else np.nan
        oi0 = OI.at(te, 3 * H)
        lows = kd[(kd.index < te + POST * D)]
        for dd in range(-PRE, POST + 1):
            day = te + dd * D
            if day not in kd.index:
                continue
            r = kd.loc[day]
            close_t = day + D
            w30 = lows[(lows.index > day - 30 * D) & (lows.index <= day)]
            since_low = (day - w30.l.idxmin()) // D if len(w30) else np.nan
            fp = f[(f.t > day) & (f.t <= close_t)] if f is not None and len(f) else None
            has_f = fp is not None and len(fp) > 0
            x = {"symbol": sym, "t": te, "день": dd, "группа": e["группа"], "ликвидации до": e["ликвидации до"],
                 "цена %": (r.c / entry - 1) * 100, "хай %": (r.h / entry - 1) * 100, "лоу %": (r.l / entry - 1) * 100,
                 "объём / норма": r.qv / vmed if vmed else np.nan,
                 "OI / OI сигнала": OI.at(close_t, 3 * H) / oi0 if oi0 == oi0 and oi0 else np.nan,
                 "OI $M": OI.at(close_t, 3 * H) / 1e6,
                 "толпа L/S": GL.at(close_t, 3 * H), "топы L/S": TP.at(close_t, 3 * H),
                 "фандинг: средняя выплата %": fp.rate.mean() * 100 if has_f else np.nan,
                 "фандинг: самая высокая выплата %": fp.rate.max() * 100 if has_f else np.nan,
                 "фандинг: самая низкая выплата %": fp.rate.min() * 100 if has_f else np.nan,
                 "интервал выплат ч": float(fp.hours.iloc[-1]) if has_f and "hours" in fp else np.nan,
                 "дней с минимума 30д": since_low}
            if lq is not None:
                q = lq[lq.t == day]
                x["ликв лонгов $M"] = q["ликв лонгов $"].sum() / 1e6 if len(q) else 0.0
                x["ликв шортов $M"] = q["ликв шортов $"].sum() / 1e6 if len(q) else 0.0
            x.update(mapd.get(close_t, {}))
            rows.append(x)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    ev = events()
    syms = sorted(ev.symbol.unique())[k_::n_]
    rows = []
    for i, s in enumerate(syms):
        try:
            rows += path(s, ev[ev.symbol == s])
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        print(f"{i + 1}/{len(syms)} {s}: строк {len(rows)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


# ---------------- сводка ----------------
METRICS = ["цена %", "объём / норма", "OI / OI сигнала", "толпа L/S", "топы L/S", "фандинг: средняя выплата %",
           "фандинг: самая высокая выплата %", "фандинг: самая низкая выплата %",
           "ликв лонгов $M", "ликв шортов $M", "дней с минимума 30д",
           "шорты до +10% / OI", "шорты до +30% / OI", "лонги до −10% / OI", "лонги до −30% / OI"]
DAYS = [-30, -14, -7, 0, 3, 7, 14, 21, 30, 45, 60, 90]


def combine():
    fs = []
    for p in glob.glob(f"{OUT}/parts/*.csv.gz"):
        try:
            x = pd.read_csv(p)
            if len(x):
                fs.append(x)
        except pd.errors.EmptyDataError:
            pass
    d = pd.concat(fs, ignore_index=True).replace([np.inf, -np.inf], np.nan)
    d.to_csv(f"{OUT}/sleep_path_days.csv.gz", index=False)
    ev = d[d["день"] == 0][["symbol", "t", "группа", "ликвидации до"]]
    out = ["# «Уснувшие» монеты: путь после сигнала — успех / середина / провал (2025–26)", "",
           "Успех — памп +50% за 90 дней без падения на −40% до него; провал — сначала −40%. Медианы по событиям. "
           "Это разбор задним числом: признаки ПОСЛЕ сигнала нельзя использовать для входа, пока не проверим, что их видно заранее.", "",
           "События: " + ", ".join(f"{g}: {n}" for g, n in ev.groupby(["ликвидации до", "группа"]).size().items()), ""]
    for m in METRICS:
        if m not in d:
            continue
        tab = d[d["день"].isin(DAYS)].groupby(["ликвидации до", "группа", "день"])[m].median().unstack("день")
        out += [f"## {m} (медиана по дням от сигнала)", "", tab.round(3).to_markdown(), ""]
    # день пампа / за 7 дней до / день худшего минимума — по каждому событию
    recs = []
    for (s, t0), g in d[d["день"].between(1, 90)].groupby(["symbol", "t"]):
        g = g.sort_values("день")
        top = g.loc[g["хай %"].idxmax()]
        bot = g.loc[g["лоу %"].idxmin()]
        pre7 = g[g["день"] == max(1, top["день"] - 7)]
        r = {"symbol": s, "t": t0, "группа": top["группа"], "ликвидации до": top["ликвидации до"],
             "день максимума": top["день"], "день минимума": bot["день"]}
        for m in METRICS[1:]:
            if m in g:
                r[f"{m} · в день максимума"] = top[m]
                r[f"{m} · за 7 дн. до максимума"] = pre7[m].iloc[0] if len(pre7) else np.nan
                r[f"{m} · в день минимума"] = bot[m]
        recs.append(r)
    R = pd.DataFrame(recs)
    R.to_csv(f"{OUT}/sleep_path_events.csv.gz", index=False)
    cols = [c_ for c_ in R.columns if "·" in c_ or c_.startswith("день ")]
    tab = R.groupby(["ликвидации до", "группа"])[cols].median().T
    out += ["## В день максимума, за 7 дней до него и в день самого глубокого минимума (медианы)", "", tab.round(3).to_markdown(), ""]
    open(f"{OUT}/sleep_path_summary.md", "w").write("\n".join(out))
    print("\n".join(out[:60]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
