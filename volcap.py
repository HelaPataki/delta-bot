"""
Объём к капитализации: (1) фитили-«мясорубки» — идёт ли цена против фитиля; (2) конец пампа — когда пропадает интерес.

Капа в момент свечи = капа CoinGecko сейчас × цена тогда / цена сейчас (то есть нынешнее число монет в обращении;
у монет с большими разблокировками капа в прошлом завышена, а «объём к капе» — занижен). Монеты без капы пропускаются.
Все USDT-перпетуалы Binance (с делистнутыми, без акций), свечи 4h, с 2022 года.

ЧАСТЬ 1. Фитиль — 4h-свеча, у которой один фитиль ≥ 2 тел, ≥ 3% цены и ≥ 60% всей свечи.
  Верхний фитиль → ждём вниз (шорт), нижний → вверх (лонг). Вход — по закрытию свечи фитиля.
  Объём: «к капе» — оборот свечи / капа × 100%; «к норме» — оборот свечи / средний за 30 дней.
  Итог: результат «против фитиля» через 4 / 12 / 24 / 72 ч, насколько цена уходила в обе стороны за 24 ч,
  вернулась ли за кончик фитиля за 24 / 72 ч. Сетка сделок: стоп 2/3/5/8% × тейк 2/3/5/8/12% × 1 / 3 дня,
  и «стоп за кончиком фитиля (+0,3%)» с тейком 1 / 2 / 3 таких стопа. Если в одной свече стоп и тейк — стоп. Комиссия 0,1%.
  Для сравнения — обычные свечи (каждая 30-я) в обе стороны.
ЧАСТЬ 2. Памп — закрытие 4h ≥ +50% от минимума 7 дней (у монеты не чаще раза в 30 дней).
  По дням от старта: оборот за сутки / капа. Пик «объёма к капе», день вершины цены (30 дней после пампа).
  «Интерес угас» — первый день после пика объёма, когда объём к капе ≤ 50% / 33% / 25% пика.
  От этого момента: результат через 3 / 7 / 14 / 30 дней, «продолжился» (+25% раньше −25% за 30 дней) или «умер» (наоборот),
  была ли уже вершина. Шорт-сделки от угасания: стоп 15/20/30 × тейк 15/20/30 × 14 / 30 дней.
MODE=prep (капы CoinGecko) → MODE=shard (SHARD/NSHARDS) → MODE=combine.
"""

import glob
import json
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-11-01"
import history as Hst  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/volcap"
H, D = 3600 * 1000, 24 * 3600 * 1000
FROM = pd.Timestamp("2022-01-01").value // 10**6
FEE = 0.1
W_STOPS, W_TAKES, W_DAYS = (2, 3, 5, 8), (2, 3, 5, 8, 12), (1, 3)
P_STOPS, P_TAKES, P_DAYS = (15, 20, 30), (15, 20, 30), (14, 30)
FADES = (0.5, 0.33, 0.25)


def trade(o, h, l, c, i, side, st, tk, n):
    """Вход по закрытию свечи i, n свечей вперёд. side=+1 лонг, −1 шорт."""
    e = c[i]
    hh, ll = h[i + 1:i + 1 + n] / e * 100 - 100, l[i + 1:i + 1 + n] / e * 100 - 100
    if side > 0:
        hs, ht = np.flatnonzero(ll <= -st), np.flatnonzero(hh >= tk)
    else:
        hs, ht = np.flatnonzero(hh >= st), np.flatnonzero(ll <= -tk)
    si = hs[0] if len(hs) else 10**9
    ti = ht[0] if len(ht) else 10**9
    if si <= ti and si < 10**9:
        return -st - FEE
    if ti < 10**9:
        return tk - FEE
    return side * (c[min(i + n, len(c) - 1)] / e - 1) * 100 - FEE


def wick_rows(sym, t, o, h, l, c, qv, capk):
    rows = []
    body = np.abs(c - o)
    up = h - np.maximum(o, c)
    dn = np.minimum(o, c) - l
    rng = h - l
    v30 = pd.Series(qv).shift(1).rolling(180, min_periods=90).mean().to_numpy()
    n = len(c)
    for i in range(180, n - 19):
        if t[i] < FROM or rng[i] <= 0:
            continue
        base = i % 30 == 0
        side = 0
        if up[i] >= 2 * body[i] and up[i] / c[i] >= 0.03 and up[i] >= 0.6 * rng[i]:
            side, tip = -1, h[i]
        elif dn[i] >= 2 * body[i] and dn[i] / c[i] >= 0.03 and dn[i] >= 0.6 * rng[i]:
            side, tip = 1, l[i]
        if not side and not base:
            continue
        cap = capk * c[i]
        common = {"symbol": sym, "t": int(t[i]), "к капе %": qv[i] / cap * 100 if cap > 0 else np.nan,
                  "к норме": qv[i] / v30[i] if v30[i] and v30[i] == v30[i] else np.nan, "оборот $M": qv[i] / 1e6}
        sides = [side] if side else [-1, 1]
        for sd in sides:
            r = dict(common, тип="фитиль" if side else "обычная", сторона="шорт" if sd < 0 else "лонг",
                     **{"фитиль %": (up[i] if sd < 0 else dn[i]) / c[i] * 100 if side else np.nan})
            for k, lab in ((1, "4ч"), (3, "12ч"), (6, "24ч"), (18, "72ч")):
                r[f"против фитиля {lab} %"] = sd * (c[i + k] / c[i] - 1) * 100
            seg_h, seg_l = h[i + 1:i + 7].max(), l[i + 1:i + 7].min()
            r["в нашу сторону 24ч %"] = (c[i] - seg_l) / c[i] * 100 if sd < 0 else (seg_h - c[i]) / c[i] * 100
            r["против нас 24ч %"] = (seg_h - c[i]) / c[i] * 100 if sd < 0 else (c[i] - seg_l) / c[i] * 100
            if side:
                for k, lab in ((6, "24ч"), (18, "72ч")):
                    seg = h[i + 1:i + 1 + k].max() if sd < 0 else l[i + 1:i + 1 + k].min()
                    r[f"за кончик {lab}"] = bool(seg > tip) if sd < 0 else bool(seg < tip)
            for st in W_STOPS:
                for tk in W_TAKES:
                    for d in W_DAYS:
                        r[f"{st}/{tk}/{d}"] = trade(o, h, l, c, i, sd, st, tk, d * 6)
            if side:
                sw = abs(tip / c[i] - 1) * 100 + 0.3
                r["стоп за кончиком %"] = sw
                for m in (1, 2, 3):
                    for d in W_DAYS:
                        r[f"кончик/{m}R/{d}"] = trade(o, h, l, c, i, sd, sw, sw * m, d * 6)
            rows.append(r)
    return rows


def pump_rows(sym, t, o, h, l, c, qv, capk):
    df = pd.DataFrame({"t": t, "o": o, "h": h, "l": l, "c": c, "qv": qv})
    df["day"] = df.t // D
    dd = df.groupby("day").agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"), qv=("qv", "sum"))
    dd["vc"] = dd.qv / (capk * dd.c) * 100
    days = dd.index.to_numpy()
    dh, dl, dc, vc = dd.h.to_numpy(), dd.l.to_numpy(), dd.c.to_numpy(), dd.vc.to_numpy()
    lo7 = pd.Series(l).rolling(42, min_periods=42).min().to_numpy()
    rows, last = [], -10**18
    for i in range(42, len(c)):
        if t[i] < FROM or not (c[i] >= lo7[i] * 1.5) or t[i] - last < 30 * D:
            continue
        last = t[i]
        j0 = int(np.searchsorted(days, t[i] // D))         # день пампа (сигнал)
        s0 = max(0, j0 - 7)
        js = s0 + int(np.argmin(dl[s0:j0 + 1]))             # день старта (минимум)
        if j0 + 61 >= len(days):
            continue
        jt = j0 + int(np.argmax(dh[j0:j0 + 31]))            # день вершины (30 дн. после сигнала)
        win = vc[js:j0 + 31]
        jp = js + int(np.nanargmax(win))                    # день пика объёма к капе
        base = {"symbol": sym, "t": int(t[i]), "рост от старта %": (dh[jt] / dl[js] - 1) * 100,
                "пик объёма к капе %": vc[jp], "день пика объёма (от сигнала)": jp - j0, "день вершины (от сигнала)": jt - j0,
                "объём к капе в день сигнала %": vc[j0], "объём к капе в день вершины %": vc[jt],
                "вершина раньше пика объёма": jt < jp}
        for fr in FADES:
            jf = next((j for j in range(jp + 1, min(len(days) - 31, jp + 60)) if vc[j] <= vc[jp] * fr), None)
            if jf is None:
                continue
            e = dc[jf]
            r = dict(base, угасание=f"≤{int(fr * 100)}% пика", **{"дней от пика объёма": jf - jp,
                     "от вершины %": (e / dh[jt] - 1) * 100, "вершина уже была": jt <= jf,
                     "рост от старта до угасания %": (e / dl[js] - 1) * 100})
            for k in (3, 7, 14, 30):
                r[f"через {k}д %"] = (dc[jf + k] / e - 1) * 100
            fut_h, fut_l = dh[jf + 1:jf + 31], dl[jf + 1:jf + 31]
            a = np.flatnonzero(fut_h >= e * 1.25)
            b = np.flatnonzero(fut_l <= e * 0.75)
            ia, ib = (a[0] if len(a) else 10**9), (b[0] if len(b) else 10**9)
            r["дальше"] = "продолжился" if ia < ib else ("умер" if ib < 10**9 else "ничего")
            r["новый хай после угасания"] = bool(dh[jf + 1:jf + 31].max() > dh[jt])
            for st in P_STOPS:
                for tk in P_TAKES:
                    for d in P_DAYS:
                        hh, ll = fut_h[:d] / e * 100 - 100, fut_l[:d] / e * 100 - 100
                        hs, ht = np.flatnonzero(hh >= st), np.flatnonzero(ll <= -tk)
                        si, ti = (hs[0] if len(hs) else 10**9), (ht[0] if len(ht) else 10**9)
                        v = -st if (si <= ti and si < 10**9) else (tk if ti < 10**9 else (1 - dc[jf + d] / e) * 100)
                        r[f"шорт {st}/{tk}/{d}"] = v - FEE
            rows.append(r)
    return rows


def prep():
    import liq_cap as LC
    os.makedirs(DIR, exist_ok=True)
    json.dump(LC.caps_with_fallback(), open(f"{DIR}/caps.json", "w"))


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    caps = json.load(open(f"{DIR}/caps.json")) if os.path.exists(f"{DIR}/caps.json") else {}
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(("BTCDOM", "USDC"))][k_::n_]
    w, p = [], []
    for n, s in enumerate(syms):
        cap_now = caps.get(Hst.base_asset(s), 0)
        if not cap_now:
            continue
        try:
            df = Hst.load_klines(s, "4h")
            if df is None or len(df) < 400:
                continue
            t = df.open_time.to_numpy().astype(np.int64)
            o, h, l, c = (df[x].to_numpy().astype(float) for x in ("open", "high", "low", "close"))
            qv = df.quote_volume.to_numpy().astype(float)
            capk = cap_now / c[-1]                        # капа на единицу цены
            w += wick_rows(s, t, o, h, l, c, qv, capk)
            p += pump_rows(s, t, o, h, l, c, qv, capk)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {s}: фитилей {len(w)}, пампов {len(p)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(w).to_csv(f"{DIR}/parts/w{k_}.csv.gz", index=False)
    pd.DataFrame(p).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def rd(pfx):
    fs = [pd.read_csv(x) for x in glob.glob(f"{DIR}/parts/{pfx}*.csv.gz") if os.path.getsize(x) > 30]
    d = pd.concat(fs, ignore_index=True) if fs else pd.DataFrame()
    d = d.replace([np.inf, -np.inf], np.nan).copy()
    d["год"] = pd.to_datetime(d.t, unit="ms").dt.year
    d["период"] = np.where(d["год"] <= 2024, "2022–24", "2025–26")
    return d


def pc(v):
    return "—" if v != v else f"{v:+.2f}%"


def sh(s):
    return "—" if not len(s) else f"{(s > 0).mean() * 100:.0f}%"


VC_BINS = [0, 0.5, 1, 2, 5, 10, 1e9]
VC_LAB = ["<0,5%", "0,5–1%", "1–2%", "2–5%", "5–10%", "≥10%"]
REL_BINS = [0, 2, 5, 10, 1e9]
REL_LAB = ["<×2", "×2–5", "×5–10", "≥×10"]


def wicks(out):
    d = rd("w")
    if not len(d):
        return out
    grid = [c_ for c_ in d.columns if c_.count("/") == 2 and c_[0].isdigit()]
    tipg = [c_ for c_ in d.columns if c_.startswith("кончик/")]
    w, b = d[d["тип"] == "фитиль"].copy(), d[d["тип"] == "обычная"].copy()
    w["гр к капе"] = pd.cut(w["к капе %"], VC_BINS, labels=VC_LAB)
    w["гр к норме"] = pd.cut(w["к норме"], REL_BINS, labels=REL_LAB)
    out += ["# Часть 1. Фитили и объём к капе", "",
            f"Фитилей: {len(w)} (верхних {int((w['сторона'] == 'шорт').sum())}, нижних {int((w['сторона'] == 'лонг').sum())}). "
            "«Против фитиля» — результат в сторону, противоположную фитилю (для верхнего — падение, для нижнего — рост), без комиссии.", ""]
    for sd in ("шорт", "лонг"):
        ws, bs = w[w["сторона"] == sd], b[b["сторона"] == sd]
        name = "Верхний фитиль → вниз (шорт)" if sd == "шорт" else "Нижний фитиль → вверх (лонг)"
        for grp in ("гр к капе", "гр к норме"):
            rows = []
            for p in ("2022–24", "2025–26"):
                x = bs[bs["период"] == p]
                rows.append({"группа": f"обычные свечи {p}", "n": len(x), **{lab: f"{pc(x[f'против фитиля {lab} %'].mean())} ({sh(x[f'против фитиля {lab} %'])})" for lab in ("4ч", "24ч", "72ч")}})
            for g_, x0 in ws.groupby(grp, observed=True):
                for p in ("2022–24", "2025–26"):
                    x = x0[x0["период"] == p]
                    if len(x) < 20:
                        continue
                    rows.append({"группа": f"{'объём к капе' if grp == 'гр к капе' else 'объём к норме'} {g_} · {p}", "n": len(x),
                                 **{lab: f"{pc(x[f'против фитиля {lab} %'].mean())} ({sh(x[f'против фитиля {lab} %'])})" for lab in ("4ч", "24ч", "72ч")},
                                 "за кончик за 24ч": f"{x['за кончик 24ч'].mean() * 100:.0f}%",
                                 "против нас 24ч (медиана)": f"{x['против нас 24ч %'].median():.1f}%"})
            out += [f"## {name}: по {'объёму к капе' if grp == 'гр к капе' else 'объёму к норме 30 дней'}", "",
                    "В ячейке — средний результат против фитиля и (доля случаев, когда цена пошла против фитиля).", "",
                    pd.DataFrame(rows).fillna("—").to_markdown(index=False), ""]
        # сетка: лучшие по 2022–24 среди больших объёмов к капе
        for lab, m in (("все фитили", ws.index == ws.index), ("объём к капе ≥ 2%", ws["к капе %"] >= 2), ("объём к капе ≥ 5%", ws["к капе %"] >= 5)):
            x0 = ws[m]
            e, l_ = x0[x0["период"] == "2022–24"], x0[x0["период"] == "2025–26"]
            if len(e) < 30:
                continue
            rk = []
            for col in grid + tipg:
                rk.append({"стоп / тейк / дней": col, "сделок 22–24": len(e), "22–24": e[col].mean(), "в плюсе 22–24": sh(e[col]),
                           "сделок 25–26": len(l_), "25–26": l_[col].mean(), "в плюсе 25–26": sh(l_[col]),
                           "обычные 25–26": bs[bs["период"] == "2025–26"][col].mean() if col in bs else np.nan,
                           **{str(y): x0[x0["год"] == y][col].mean() for y in range(2022, 2027)}})
            rk = pd.DataFrame(rk).sort_values("22–24", ascending=False).head(8)
            for c_ in ["22–24", "25–26", "обычные 25–26"] + [str(y) for y in range(2022, 2027)]:
                rk[c_] = rk[c_].map(pc)
            out += [f"### {name}, {lab}: лучшие 8 сделок по 2022–24 (с комиссией)", "",
                    "«кончик/2R/1» — стоп за кончиком фитиля, тейк = 2 таких стопа, 1 день.", "",
                    rk.to_markdown(index=False), ""]
    return out


def pumps(out):
    d = rd("p")
    if not len(d):
        return out
    one = d.drop_duplicates(["symbol", "t"])
    out += ["# Часть 2. Пампы: когда пропадает интерес (объём к капе по дням)", "",
            f"Пампов: {len(one)}. День 0 — день, когда цена стала +50% от минимума 7 дней.", ""]
    s = {"пик объёма к капе, медиана": f"{one['пик объёма к капе %'].median():.1f}%",
         "день пика объёма от сигнала, медиана": f"{one['день пика объёма (от сигнала)'].median():.0f}",
         "день вершины цены от сигнала, медиана": f"{one['день вершины (от сигнала)'].median():.0f}",
         "вершина раньше пика объёма": f"{one['вершина раньше пика объёма'].mean() * 100:.0f}%",
         "объём к капе в день вершины / пик, медиана": f"{(one['объём к капе в день вершины %'] / one['пик объёма к капе %']).median() * 100:.0f}%"}
    out += ["| показатель | значение |", "|:--|--:|"] + [f"| {k} | {v} |" for k, v in s.items()] + [""]
    one = one.copy()
    one["гр пика"] = pd.cut(one["пик объёма к капе %"], [0, 20, 50, 100, 200, 1e9], labels=["<20%", "20–50%", "50–100%", "100–200%", "≥200%"])
    rows = []
    for g_, x in one.groupby("гр пика", observed=True):
        rows.append({"пик объёма к капе": g_, "пампов": len(x), "рост от старта до вершины, медиана": f"{x['рост от старта %'].median():.0f}%",
                     "день вершины, медиана": f"{x['день вершины (от сигнала)'].median():.0f}",
                     "вершина раньше пика объёма": f"{x['вершина раньше пика объёма'].mean() * 100:.0f}%"})
    out += ["## Насколько большой пик объёма к капе — и что с пампом", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    for fr in d["угасание"].unique():
        x0 = d[d["угасание"] == fr]
        rows = []
        for p in ("2022–24", "2025–26"):
            x = x0[x0["период"] == p]
            if not len(x):
                continue
            rows.append({"период": p, "случаев": len(x), "дней от пика объёма (мед.)": f"{x['дней от пика объёма'].median():.0f}",
                         "вершина уже была": f"{x['вершина уже была'].mean() * 100:.0f}%",
                         "цена от вершины (мед.)": f"{x['от вершины %'].median():.0f}%",
                         "умер": f"{(x['дальше'] == 'умер').mean() * 100:.0f}%", "продолжился": f"{(x['дальше'] == 'продолжился').mean() * 100:.0f}%",
                         "новый хай за 30д": f"{x['новый хай после угасания'].mean() * 100:.0f}%",
                         **{f"через {k}д (мед.)": f"{x[f'через {k}д %'].median():+.1f}%" for k in (3, 7, 14, 30)}})
        out += [f"## Интерес угас: объём к капе {fr}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
        tcols = [c_ for c_ in x0.columns if c_.startswith("шорт ")]
        rk = []
        for col in tcols:
            e, l_ = x0[x0["период"] == "2022–24"][col], x0[x0["период"] == "2025–26"][col]
            rk.append({"шорт стоп / тейк / дней": col[5:], "22–24": pc(e.mean()), "в плюсе 22–24": sh(e), "25–26": pc(l_.mean()),
                       "в плюсе 25–26": sh(l_), **{str(y): pc(x0[x0['год'] == y][col].mean()) for y in range(2022, 2027)},
                       "_s": e.mean()})
        rk = pd.DataFrame(rk).sort_values("_s", ascending=False).drop(columns="_s").head(6)
        out += [f"### Шорт от угасания ({fr}): лучшие 6 по 2022–24", "", rk.to_markdown(index=False), ""]
    return out


def combine():
    out = wicks([])
    out = pumps(out)
    open(f"{DIR}/volcap_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE"), shard)()
