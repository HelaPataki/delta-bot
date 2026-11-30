"""
Шорт после всплеска +30% при глубоко отрицательном фандинге: проверка на 2025 году и чем удачные сделки
отличаются от неудачных.

Всплеск — часовая или 4-часовая свеча (по биржевой сетке), где от открытия до максимума ≥ +30% (у монеты не чаще раза
в сутки по каждому таймфрейму), январь 2025 — октябрь 2026. Сигнал — ПЕРВАЯ выплата фандинга после всплеска,
если она ≤ −0,25% за выплату (как на Binance, без пересчёта на 8 ч). Вход — открытие часа выплаты.
Сделки — шорт, часовые свечи, стоп / тейк по цене, если в одном часе стоп и тейк — стоп, комиссия 0,1%,
и фандинг за время сделки (шорт платит при отрицательном): стоп 10/15/20 × тейк 15/20/30 × 24 / 72 / 168 ч.
Признаки на момент входа (только прошлое):
  выплата и интервал фандинга (и сменился ли за 3 дня), размер всплеска, где цена от кончика, часов от всплеска,
  цена за 7 дней до всплеска, оборот 24 ч, капа, спот, OI за 24 ч, толпа и топы L/S (и изменение за 24 ч),
  карта ликвидаций L3: шорты до +10% и лонги до −10% в % капы, BTC за 7 дней.
MODE=prep → MODE=shard (SHARD/NSHARDS) → MODE=combine.
"""

import datetime as dt
import glob
import json
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2024-11-01"
import history as Hst  # noqa: E402
import pump_funding as PF  # noqa: E402
import pump_life as PL  # noqa: E402
import spike1h as S1  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/spike_short"
H, D = 3600 * 1000, 24 * 3600 * 1000
T0 = pd.Timestamp("2025-01-01").value // 10**6
T1 = pd.Timestamp("2026-11-01").value // 10**6
SPIKE, PAY_MAX = 30.0, -0.25
STOPS, TAKES, HOLDS = (10, 15, 20), (15, 20, 30), (24, 72, 168)
MAIN = "15/30/72"


def liq(k, met, t_entry, cap_t):
    import live_l3 as L3
    kk = k[(k.open_time + H <= t_entry) & (k.open_time > t_entry - 40 * D)].reset_index(drop=True)
    mm = met[(met.t <= t_entry) & (met.t > t_entry - 40 * D)].reset_index(drop=True)
    if len(kk) < 48 or not len(mm):
        return np.nan, np.nan
    ser = L3.condition_series(kk, mm, cap_t, hours=1)
    return (ser[-1]["up"], ser[-1]["dn"]) if ser else (np.nan, np.nan)


def coin(sym, cap_now, spot, btc):
    f = PF.funding_full(sym)
    if f is None or not len(f):
        return []
    k = S1.kl(sym, dt.date(2024, 11, 1), dt.date(2026, 11, 20))
    if k is None or len(k) < 500:
        return []
    t = k.open_time.to_numpy().astype(np.int64)
    o, h, l, c, qv = (k[x].to_numpy(float) for x in ("open", "high", "low", "close", "quote_volume"))
    cands = {"1ч": [(i, i) for i in range(200, len(t))],
             "4ч": [(b, b + 3) for b in range(200, len(t) - 3) if t[b] % (4 * H) == 0 and t[b + 3] == t[b] + 3 * H]}
    events = []
    for tf, lst in cands.items():
        last = -10**18
        for b, i in lst:
            if t[b] < T0 or t[b] >= T1 or o[b] <= 0 or t[b] - last < D:
                continue
            tip = h[b:i + 1].max()
            if (tip / o[b] - 1) * 100 < SPIKE:
                continue
            last = t[b]
            after = f[f.t > t[i]]
            if not len(after):
                continue
            fp = after.iloc[0]
            if float(fp.rate) * 100 > PAY_MAX:
                continue
            j = int(np.searchsorted(t, int(fp.t)))
            if j >= len(t) or j + 168 > len(t) or t[j] - int(fp.t) > H:
                continue
            events.append((tf, b, i, j, tip, fp))
    if not events:
        return []
    days = set()
    for _, b, i, j, _, _ in events:
        de = dt.datetime.fromtimestamp(int(t[j]) / 1000, dt.timezone.utc).date()
        days |= {de - dt.timedelta(days=x) for x in range(41)}
    met = PL.metrics(sym, days)
    OI, LS, TOP = PL.AsOf(met, "oi_usd"), PL.AsOf(met, "glob"), PL.AsOf(met, "top_pos")
    capk = cap_now / c[-1] if cap_now else np.nan
    bt, bc = btc
    rows = []
    for tf, b, i, j, tip, fp in events:
        te, e = int(t[j]), o[j]
        r = {"symbol": sym, "свеча": tf, "t_всплеск": int(t[b]), "t": te,
             "выплата %": float(fp.rate) * 100, "интервал ч": float(fp.hours),
             "всплеск %": (tip / o[b] - 1) * 100, "цена от кончика %": (e / tip - 1) * 100,
             "часов от всплеска": (te - int(t[i]) - H) / H + 1,
             "цена 7д до всплеска %": (o[b] / c[b - 168] - 1) * 100 if b >= 168 else np.nan,
             "оборот 24ч $M": qv[max(0, j - 24):j].sum() / 1e6,
             "капа $M": capk * e / 1e6 if capk == capk else np.nan,
             "спот": Hst.base_asset(sym) in spot}
        y = f[(f.t <= te) & (f.t > te - 3 * D)]
        r["интервал сменился за 3д"] = bool(y.hours.nunique() > 1) if len(y) else False
        oi0, oi24 = OI.at(te, 3 * H), OI.at(te - D, 3 * H)
        r["OI за 24ч %"] = (oi0 / oi24 - 1) * 100 if oi24 and oi24 == oi24 and oi0 == oi0 else np.nan
        l0, l24 = LS.at(te, 3 * H), LS.at(te - D, 3 * H)
        r["толпа L/S"], r["толпа за 24ч изм."] = l0, l0 - l24
        r["топы L/S"] = TOP.at(te, 3 * H)
        q = int(np.searchsorted(bt, te)) - 1
        r["BTC 7д %"] = (bc[q] / bc[q - 42] - 1) * 100 if q >= 42 else np.nan
        try:
            up, dn = liq(k, met, te, capk * e) if capk == capk and met is not None and len(met) else (np.nan, np.nan)
        except Exception as ex:  # noqa: BLE001
            print(sym, "карта", repr(ex), flush=True)
            up, dn = np.nan, np.nan
        r["шорты выше +10% (% капы)"], r["лонги ниже −10% (% капы)"] = up, dn
        for st in STOPS:
            for tk in TAKES:
                for n in HOLDS:
                    v, jx = S1.sim_x(o, h, l, c, j, e, -1, st, tk, n)
                    r[f"{st}/{tk}/{n}"] = round(v + S1.fund_pnl(f, te - 1, int(t[jx]) + H, -1), 3)
                    if f"{st}/{tk}/{n}" == MAIN:
                        r["без фандинга"] = round(v, 3)
                        r["выход"] = int(t[jx]) + H
        rows.append(r)
    return rows


def prep():
    import liq_cap as LC
    import liq_fade_feat as LF
    os.makedirs(DIR, exist_ok=True)
    json.dump(LC.caps_with_fallback(), open(f"{DIR}/caps.json", "w"))
    json.dump(sorted(LF.spot_bases()), open(f"{DIR}/spot.json", "w"))


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    caps = json.load(open(f"{DIR}/caps.json")) if os.path.exists(f"{DIR}/caps.json") else {}
    spot = set(json.load(open(f"{DIR}/spot.json"))) if os.path.exists(f"{DIR}/spot.json") else set()
    b = Hst.load_klines("BTCUSDT", "4h")
    btc = (b.open_time.to_numpy().astype(np.int64), b.close.to_numpy())
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(("BTCDOM", "USDC"))][k_::n_]
    rows = []
    for n, s in enumerate(syms):
        try:
            rows += coin(s, caps.get(Hst.base_asset(s), 0), spot, btc)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {s}: сигналов {len(rows)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def pc(v):
    return "—" if v != v else f"{v:+.2f}%"


def win(s):
    return "—" if not len(s) else f"{(s > 0).mean() * 100:.0f}%"


FEATS = ["выплата %", "интервал ч", "интервал сменился за 3д", "всплеск %", "цена от кончика %", "часов от всплеска",
         "цена 7д до всплеска %", "оборот 24ч $M", "капа $M", "спот", "OI за 24ч %", "толпа L/S", "толпа за 24ч изм.",
         "топы L/S", "шорты выше +10% (% капы)", "лонги ниже −10% (% капы)", "BTC 7д %"]


def boolcol(s):
    return s.map(lambda x: str(x).strip().lower() in ("true", "1", "1.0"))


def combine():
    fs = []
    for p in glob.glob(f"{DIR}/parts/*.csv.gz"):
        try:
            x = pd.read_csv(p)
            if len(x):
                fs.append(x)
        except pd.errors.EmptyDataError:
            pass
    d = pd.concat(fs, ignore_index=True).replace([np.inf, -np.inf], np.nan).copy()
    for c_ in ("спот", "интервал сменился за 3д"):
        d[c_] = boolcol(d[c_])
    d["год"] = pd.to_datetime(d.t, unit="ms").dt.year
    d.to_csv(f"{DIR}/spike_short_trades.csv.gz", index=False)
    grid = [c_ for c_ in d.columns if c_.count("/") == 2]
    out = ["# Шорт после всплеска +30% при глубоко отрицательном фандинге: 2025 и 2026", "",
           "Выплата — первая выплата фандинга после всплеска, % за выплату (как на Binance). Результат — % цены на сделку "
           "с комиссией и фандингом за время сделки; в скобках — доля в плюсе.", ""]
    # 1) по порогам и годам
    rows = []
    for lab, m in (("≤ −1,5%", d["выплата %"] <= -1.5), ("−1,5…−0,6%", (d["выплата %"] > -1.5) & (d["выплата %"] <= -0.6)),
                   ("≤ −0,6% (всё)", d["выплата %"] <= -0.6), ("−0,6…−0,25%", d["выплата %"] > -0.6)):
        for tf in ("1ч", "4ч", "оба"):
            x0 = d[m] if tf == "оба" else d[m & (d["свеча"] == tf)]
            r = {"выплата": lab, "свеча": tf}
            for y in (2025, 2026):
                x = x0[x0["год"] == y]
                r[f"сделок {y}"] = len(x)
                r[f"{MAIN} {y}"] = f"{pc(x[MAIN].mean())} ({win(x[MAIN])})"
                r[f"без фандинга {y}"] = pc(x["без фандинга"].mean())
            rows.append(r)
    out += ["## Шорт 15 / 30 / 72 ч по порогам выплаты и годам", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # 2) сетка для ≤ −0,6%
    g0 = d[d["выплата %"] <= -0.6]
    rk = []
    for col in grid:
        rk.append({"стоп / тейк / часов": col, **{f"{y}": f"{pc(g0[g0['год'] == y][col].mean())} ({win(g0[g0['год'] == y][col])})" for y in (2025, 2026)},
                   "_s": min(g0[g0["год"] == y][col].mean() for y in (2025, 2026))})
    rk = pd.DataFrame(rk).sort_values("_s", ascending=False).drop(columns="_s")
    out += ["## Выплата ≤ −0,6%: все варианты стоп / тейк / срок (лучшие сверху — по худшему году)", "", rk.to_markdown(index=False), ""]
    # 3) удачные против неудачных
    g0 = g0.copy()
    g0["удачная"] = g0[MAIN] > 0
    rows = []
    for f_ in FEATS:
        if f_ not in g0:
            continue
        row = {"признак": f_}
        for y in (2025, 2026):
            x = g0[g0["год"] == y]
            a, b = x[x["удачная"]][f_].astype(float), x[~x["удачная"]][f_].astype(float)
            row[f"удачные {y}"] = f"{a.median():.3g}" if a.notna().any() else "—"
            row[f"неудачные {y}"] = f"{b.median():.3g}" if b.notna().any() else "—"
        rows.append(row)
    out += ["## Удачные против неудачных (выплата ≤ −0,6%, шорт 15/30/72): медианы признаков", "",
            "Для «да/нет» — доля «да».", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # 4) группы по признакам
    out += ["## Признаки по группам (выплата ≤ −0,6%), границы — четверти по обоим годам", ""]
    for f_ in FEATS:
        v = g0[f_]
        if v.dropna().nunique() < 2:
            continue
        if v.dtype == bool or v.dropna().nunique() <= 4:
            grp = [(f"{u}", v == u) for u in sorted(v.dropna().unique())]
        else:
            qs = np.unique(np.nanquantile(v.astype(float), [0, .25, .5, .75, 1]))
            qs[0], qs[-1] = -np.inf, np.inf
            grp = [(f"{a:.3g} … {b:.3g}".replace("-inf", "−∞").replace("inf", "∞"), (v > a) & (v <= b)) for a, b in zip(qs[:-1], qs[1:])]
        rows = []
        for lab, m in grp:
            r = {f_: lab}
            for y in (2025, 2026):
                x = g0[m & (g0["год"] == y)]
                r[f"{y}"] = f"{pc(x[MAIN].mean())} ({win(x[MAIN])}, {len(x)})" if len(x) else "—"
            rows.append(r)
        out += [f"### {f_}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    open(f"{DIR}/spike_short_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE"), shard)()
