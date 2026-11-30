"""
Шорт на угасании пампа: все фильтры (очевидные и нет) + сравнение с простым «шорт через N дней после пампа».

Памп — закрытие 4h ≥ +50% от минимума 7 дней (не чаще раза в 30 дней на монету), с 2022 года, без акций.
Объём к капе по дням (капа = капа CoinGecko сейчас × цена тогда / цена сейчас).
СОБЫТИЯ:
  угасание ≤50% / ≤33% / ≤25% — первый день после дня пампа, когда объём к капе ≤ этой доли от максимума,
    известного на тот день (с начала пампа до вчера). Всё — только по прошлому, без взгляда вперёд;
  база 3 / 5 / 7 дн. — просто N дней после дня пампа (для сравнения).
  Вход — открытие 4h-свечи 04:00 UTC следующего дня (06:00 Киев зимой / 07:00 летом).
СДЕЛКИ (шорт, 4h-свечи, если в свече стоп и тейк — стоп, комиссия 0,1%, фандинг не учтён):
  стоп 15/20/30 × тейк 15/20/30 × 14/30 дней.
ПРИЗНАКИ на момент входа:
  очевидные — оборот 7 дней, капа, есть ли спот, возраст монеты (и «свежий листинг» ≤ 45 дн.), BTC к MA50, размер пампа;
  скорость — дней от старта до вершины, дней с вершины (вершина — максимум, известный к входу);
  объём — пик объёма к капе, объём в день вершины к пику;
  сколько отдали — цена от вершины;
  OI — к дню пика объёма и за 3 дня;
  толпа / топы — L/S на входе, изменение толпы от дня пика объёма;
  фандинг — вспышки за 30 дней до пампа, вспышки во время пампа, средний за 3 дня, отрицательные выплаты за 3 дня;
  карта ликвидаций (модель L3, только для угасания ≤33%) — шорты до +10% и лонги до −10% в % капы.
MODE=prep → MODE=shard (SHARD/NSHARDS) → MODE=combine.
"""

import datetime as dt
import glob
import json
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-11-01"
import funding_entry as FE  # noqa: E402
import history as Hst  # noqa: E402
import pump_funding as PF  # noqa: E402
import pump_life as PL  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/vol_fade"
H, D = 3600 * 1000, 24 * 3600 * 1000
FROM = pd.Timestamp("2022-01-01").value // 10**6
FEE = 0.1
STOPS, TAKES, DAYS = (15, 20, 30), (15, 20, 30), (14, 30)
FADES = {"угасание ≤50%": 0.5, "угасание ≤33%": 0.33, "угасание ≤25%": 0.25}
BASES = {"база 3 дн.": 3, "база 5 дн.": 5, "база 7 дн.": 7}
MAIN = "30/15/30"


def short(o, h, l, c, t, i, st, tk, d):
    e = o[i]
    m = min(d * 6, len(o) - i)
    up, dn = h[i:i + m] / e * 100 - 100, 100 - l[i:i + m] / e * 100
    hs, ht = np.flatnonzero(up >= st), np.flatnonzero(dn >= tk)
    si, ti = (hs[0] if len(hs) else 10**9), (ht[0] if len(ht) else 10**9)
    if si <= ti and si < 10**9:
        return -st - FEE, int(t[i + si]) + 4 * H
    if ti < 10**9:
        return tk - FEE, int(t[i + ti]) + 4 * H
    return (1 - c[i + m - 1] / e) * 100 - FEE, int(t[i + m - 1]) + 4 * H


def liq(sym, t_close, cap_t, k1h, met):
    import live_l3 as L3
    k = k1h[(k1h.open_time + H <= t_close) & (k1h.open_time > t_close - 40 * D)].reset_index(drop=True)
    m = met[(met.t <= t_close) & (met.t > t_close - 40 * D)].reset_index(drop=True)
    if not len(k) or not len(m):
        return np.nan, np.nan
    ser = L3.condition_series(k, m, cap_t, hours=1)
    return (ser[-1]["up"], ser[-1]["dn"]) if ser else (np.nan, np.nan)


def coin(sym, cap_now, spot, btc):
    df = Hst.load_klines(sym, "4h")
    if df is None or len(df) < 400:
        return []
    t = df.open_time.to_numpy().astype(np.int64)
    o, h, l, c = (df[x].to_numpy().astype(float) for x in ("open", "high", "low", "close"))
    qv = df.quote_volume.to_numpy().astype(float)
    capk = cap_now / c[-1]
    first = int(t[0])
    dd = pd.DataFrame({"day": t // D, "h": h, "l": l, "c": c, "qv": qv}).groupby("day").agg(
        h=("h", "max"), l=("l", "min"), c=("c", "last"), qv=("qv", "sum"))
    days = dd.index.to_numpy()
    dh, dl, dc, dq = dd.h.to_numpy(), dd.l.to_numpy(), dd.c.to_numpy(), dd.qv.to_numpy()
    vc = dq / (capk * dc) * 100
    lo7 = pd.Series(l).rolling(42, min_periods=42).min().to_numpy()
    pumps, last = [], -10**18
    for i in range(42, len(c)):
        if t[i] >= FROM and c[i] >= lo7[i] * 1.5 and t[i] - last >= 30 * D:
            pumps.append(i)
            last = t[i]
    if not pumps:
        return []
    f = PF.funding_full(sym)
    fl = FE.flashes(f) if f is not None else np.array([], np.int64)
    # события
    evs = []
    for i in pumps:
        j0 = int(np.searchsorted(days, t[i] // D))
        if j0 + 45 >= len(days):
            continue
        s0 = max(0, j0 - 7)
        js = s0 + int(np.argmin(dl[s0:j0 + 1]))
        info = {"i": i, "j0": j0, "js": js}
        # угасание считается только по прошлому: пик объёма к капе — максимум С НАЧАЛА пампа ДО этого дня
        for name, fr in FADES.items():
            jf = next((j for j in range(j0 + 1, min(len(days) - 32, j0 + 60))
                       if vc[j] <= np.nanmax(vc[js:j]) * fr), None)
            if jf is not None:
                evs.append((name, jf, info))
        for name, n in BASES.items():
            evs.append((name, j0 + n, info))
    met_days, k1 = set(), None
    for k_, (name, jf, info) in enumerate(evs):
        js = info["js"]
        jp = js + int(np.nanargmax(vc[js:jf + 1]))           # пик объёма, известный к дню входа
        jt = js + int(np.argmax(dh[js:jf + 1]))              # вершина цены, известная к дню входа
        evs[k_] = (name, jf, dict(info, jp=jp, jt=jt))
    for name, jf, info in evs:
        for j in (info["jp"], jf - 3, jf, jf + 1):
            met_days.add(dt.date(1970, 1, 1) + dt.timedelta(days=int(days[min(j, len(days) - 1)])))
        if name == "угасание ≤33%":
            de = dt.date(1970, 1, 1) + dt.timedelta(days=int(days[jf]) + 1)
            met_days |= {de - dt.timedelta(days=x) for x in range(41)}
    met = PL.metrics(sym, met_days)
    OI = PL.AsOf(met, "oi_usd")
    LS, TOP = PL.AsOf(met, "glob"), PL.AsOf(met, "top_pos")
    bt, bc, bma = btc
    rows = []
    for name, jf, info in evs:
        te = int(days[jf] + 1) * D + 4 * H                    # 04:00 UTC следующего дня
        i = int(np.searchsorted(t, te))
        if i >= len(t) or t[i] != te or i + 180 > len(t):
            continue
        e = o[i]
        js, jt, jp, j0 = info["js"], info["jt"], info["jp"], info["j0"]
        tp = int(days[jp] + 1) * D
        r = {"symbol": sym, "событие": name, "t": te, "t_памп": int(t[info["i"]])}
        r["оборот 7д $M"] = dq[max(0, jf - 6):jf + 1].mean() / 1e6
        r["капа $M"] = capk * e / 1e6
        r["спот"] = Hst.base_asset(sym) in spot
        r["возраст дн."] = (te - first) / D
        b = int(np.searchsorted(bt, te)) - 1
        r["BTC к MA50 %"] = (bc[b] / bma[b] - 1) * 100 if b >= 0 and bma[b] == bma[b] else np.nan
        r["рост пампа %"] = (dh[jt] / dl[js] - 1) * 100       # до максимума, известного к входу
        r["дней старт→вершина"] = jt - js
        r["дней с вершины"] = jf - jt
        r["пик объёма к капе %"] = vc[jp]
        r["объём в день вершины к пику"] = vc[jt] / vc[jp] if vc[jp] > 0 else np.nan
        r["от вершины %"] = (e / dh[js:jf + 1].max() - 1) * 100       # от максимума, известного к входу
        oi_e, oi_p, oi_3 = OI.at(te, 3 * H), OI.at(tp, 3 * H), OI.at(te - 3 * D, 3 * H)
        r["OI к дню пика объёма %"] = (oi_e / oi_p - 1) * 100 if oi_p and oi_p == oi_p and oi_e == oi_e else np.nan
        r["OI за 3 дня %"] = (oi_e / oi_3 - 1) * 100 if oi_3 and oi_3 == oi_3 and oi_e == oi_e else np.nan
        ls_e, ls_p = LS.at(te, 3 * H), LS.at(tp, 3 * H)
        r["толпа L/S"], r["толпа от пика объёма"] = ls_e, ls_e - ls_p
        r["топы L/S"] = TOP.at(te, 3 * H)
        tps = int(t[info["i"]])
        r["вспышек 30д до пампа"] = int(((fl > tps - 30 * D) & (fl <= tps)).sum())
        r["вспышек во время пампа"] = int(((fl > tps) & (fl <= te)).sum())
        if f is not None and len(f):
            x = f[(f.t <= te) & (f.t > te - 3 * D)]
            r["фандинг 3д %"] = x.rate8.mean() if len(x) else np.nan
            r["отрицательных 3д"] = int((x.rate8 < 0).sum())
        if name == "угасание ≤33%":
            if k1 is None:
                d0 = dt.date(1970, 1, 1) + dt.timedelta(days=int(days[0]))
                k1 = PL.klines_any("um", sym, max(d0, dt.date(2021, 11, 1)), dt.date(1970, 1, 1) + dt.timedelta(days=int(days[-1])))
            try:
                up, dn = liq(sym, te, capk * e, k1, met) if k1 is not None and met is not None else (np.nan, np.nan)
            except Exception as ex:  # noqa: BLE001
                print(sym, "карта", repr(ex), flush=True)
                up, dn = np.nan, np.nan
            r["шорты выше +10% (% капы)"], r["лонги ниже −10% (% капы)"] = up, dn
        for st in STOPS:
            for tk in TAKES:
                for d in DAYS:
                    v, ex = short(o, h, l, c, t, i, st, tk, d)
                    r[f"{st}/{tk}/{d}"] = round(v, 3)
                    if f"{st}/{tk}/{d}" in ("30/15/30", "30/15/14", "20/15/14", "20/20/14", "15/15/14", "30/30/30"):
                        r[f"выход {st}/{tk}/{d}"] = ex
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
    bc = b.close.to_numpy()
    btc = (b.open_time.to_numpy().astype(np.int64), bc, pd.Series(bc).rolling(300).mean().to_numpy())
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(("BTCDOM", "USDC"))][k_::n_]
    rows = []
    for n, s in enumerate(syms):
        cap = caps.get(Hst.base_asset(s), 0)
        if not cap:
            continue
        try:
            rows += coin(s, cap, spot, btc)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {s}: событий {len(rows)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


FEATS = ["оборот 7д $M", "капа $M", "спот", "возраст дн.", "BTC к MA50 %", "рост пампа %", "дней старт→вершина",
         "дней с вершины", "пик объёма к капе %", "объём в день вершины к пику", "от вершины %",
         "OI к дню пика объёма %", "OI за 3 дня %", "толпа L/S", "толпа от пика объёма", "топы L/S",
         "вспышек 30д до пампа", "вспышек во время пампа", "фандинг 3д %", "отрицательных 3д",
         "шорты выше +10% (% капы)", "лонги ниже −10% (% капы)"]
PER = ("2022–24", "2025–26")
SHOW = ("30/15/30", "30/15/14", "20/15/14", "20/20/14", "15/15/14", "30/30/30")


def pc(v):
    return "—" if v != v else f"{v:+.2f}%"


def win(s):
    return "—" if not len(s) else f"{(s > 0).mean() * 100:.0f}%"


def groups(d, col, early):
    x = early[col].dropna()
    if x.dtype == bool or set(x.unique()) <= {True, False, 0, 1}:
        return [("да", d[col] == True), ("нет", d[col] == False)]  # noqa: E712
    if x.nunique() <= 6:
        vals = sorted(x.unique())
        return [(f"{v:g}", d[col] == v) for v in vals[:-1]] + [(f"≥{vals[-1]:g}", d[col] >= vals[-1])]
    qs = np.unique(np.quantile(x, [0, .2, .4, .6, .8, 1]))
    qs[0], qs[-1] = -np.inf, np.inf
    out = []
    for a, b in zip(qs[:-1], qs[1:]):
        lab = f"{a:.3g} … {b:.3g}".replace("-inf", "−∞").replace("inf", "∞")
        out.append((lab, (d[col] > a) & (d[col] <= b)))
    return out


def combine():
    fs = [pd.read_csv(p) for p in glob.glob(f"{DIR}/parts/*.csv.gz") if os.path.getsize(p) > 30]
    d = pd.concat(fs, ignore_index=True).replace([np.inf, -np.inf], np.nan).copy()
    d["год"] = pd.to_datetime(d.t, unit="ms").dt.year
    d["период"] = np.where(d["год"] <= 2024, PER[0], PER[1])
    d["мес"] = pd.to_datetime(d.t, unit="ms").dt.to_period("M")
    keep = [c for c in d.columns if c.count("/") != 2 or c in SHOW or c.startswith("выход")]
    d[keep].drop(columns="мес").to_csv(f"{DIR}/fade_trades.csv.gz", index=False)
    out = ["# Шорт на угасании пампа: фильтры и сравнение с «просто через N дней»", "",
           "Стоп / тейк / дней — % цены, шорт, комиссия 0,1%. В ячейке: средний результат (доля в плюсе).", ""]
    # 1) события против базы
    rows = []
    for ev, g in d.groupby("событие"):
        r = {"событие": ev}
        for p in PER:
            x = g[g["период"] == p]
            r[f"n {p}"] = len(x)
            for col in ("30/15/30", "20/15/14", "15/15/14"):
                r[f"{col} {p}"] = f"{pc(x[col].mean())} ({win(x[col])})"
        late = g[g["период"] == PER[1]]
        r["в месяц 25–26"] = f"{late.groupby('мес').size().mean():.0f}" if len(late) else "—"
        for y in range(2022, 2027):
            r[str(y)] = pc(g[g["год"] == y]["30/15/30"].mean())
        rows.append(r)
    out += ["## Угасание объёма против «просто через N дней после пампа»", "",
            "Годы — для 30/15/30.", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # 2) фильтры на угасании ≤33%
    g0 = d[d["событие"] == "угасание ≤33%"].copy()
    early = g0[g0["период"] == PER[0]]
    base = {p: {c: g0[g0["период"] == p][c].mean() for c in SHOW} for p in PER}
    out += ["## Фильтры для «угасание ≤33%» (границы групп — по 2022–24)", "",
            "Хорошая группа — та, где результат выше среднего в обоих периодах.", "",
            f"Среднее без фильтров: 30/15/30 — {pc(base[PER[0]]['30/15/30'])} / {pc(base[PER[1]]['30/15/30'])}; "
            f"20/15/14 — {pc(base[PER[0]]['20/15/14'])} / {pc(base[PER[1]]['20/15/14'])}.", ""]
    cand = []
    for col in FEATS:
        if col not in g0 or g0[col].notna().sum() < 100:
            continue
        rows = []
        for lab, m in groups(g0, col, early):
            r = {col: lab}
            for p in PER:
                x = g0[m & (g0["период"] == p)]
                r[f"n {p}"] = len(x)
                for c_ in ("30/15/30", "20/15/14"):
                    r[f"{c_} {p}"] = f"{pc(x[c_].mean())} ({win(x[c_])})" if len(x) else "—"
            rows.append(r)
            e_, l_ = g0[m & (g0["период"] == PER[0])], g0[m & (g0["период"] == PER[1])]
            if len(e_) >= 40 and len(l_) >= 40:
                for c_ in ("30/15/30", "20/15/14"):
                    cand.append({"признак": col, "группа": lab, "вариант": c_, "n 22–24": len(e_), "n 25–26": len(l_),
                                 "22–24": e_[c_].mean(), "25–26": l_[c_].mean(),
                                 "в плюсе 22–24": (e_[c_] > 0).mean() * 100, "в плюсе 25–26": (l_[c_] > 0).mean() * 100,
                                 "прибавка": min(e_[c_].mean() - base[PER[0]][c_], l_[c_].mean() - base[PER[1]][c_]),
                                 "_m": m})
        out += [f"### {col}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    cd = pd.DataFrame(cand)
    if len(cd):
        good = cd[cd["прибавка"] > 0].sort_values("прибавка", ascending=False)
        show = good.drop(columns="_m").head(15).copy()
        for c_ in ("22–24", "25–26"):
            show[c_] = show[c_].map(pc)
        for c_ in ("в плюсе 22–24", "в плюсе 25–26"):
            show[c_] = show[c_].map(lambda v: f"{v:.0f}%")
        show["прибавка"] = show["прибавка"].map(lambda v: f"{v:+.2f}")
        out += ["## Лучшие одиночные фильтры (лучше среднего в обоих периодах)", "", show.to_markdown(index=False), ""]
        # пары
        top = good.drop_duplicates(["признак", "группа"]).head(14)
        pairs = []
        tl = top.to_dict("records")
        for a in range(len(tl)):
            for b in range(a + 1, len(tl)):
                if tl[a]["признак"] == tl[b]["признак"]:
                    continue
                m = tl[a]["_m"] & tl[b]["_m"]
                for c_ in ("30/15/30", "20/15/14"):
                    e_, l_ = g0[m & (g0["период"] == PER[0])][c_], g0[m & (g0["период"] == PER[1])][c_]
                    if len(e_) < 40 or len(l_) < 40:
                        continue
                    yrs = [g0[m & (g0["год"] == y)][c_].mean() for y in range(2022, 2027)]
                    pairs.append({"сочетание": f"{tl[a]['признак']}: {tl[a]['группа']} + {tl[b]['признак']}: {tl[b]['группа']}", "вариант": c_,
                                  "n 22–24": len(e_), "n 25–26": len(l_), "22–24": pc(e_.mean()), "в плюсе 22–24": win(e_),
                                  "25–26": pc(l_.mean()), "в плюсе 25–26": win(l_),
                                  "в месяц 25–26": f"{g0[m & (g0['период'] == PER[1])].groupby('мес').size().mean():.1f}",
                                  "худший год": pc(np.nanmin(yrs)), "_s": min(e_.mean(), l_.mean())})
        if pairs:
            pt = pd.DataFrame(pairs).sort_values("_s", ascending=False).drop(columns="_s").head(15)
            out += ["## Лучшие пары фильтров (по худшему из двух периодов)", "", pt.to_markdown(index=False), ""]
    open(f"{DIR}/vol_fade_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE"), shard)()
