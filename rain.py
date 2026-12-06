"""
Сетапы «RAIN» из видео (шпаргалка ATAS), проверка на кластерах Binance (06.12.2026).
Данные: все сделки (aggTrades) 2025-01-01 … 2026-11-30, те же 16 альтов, что в footprint.py.
Бары: 1) часовые свечи; 2) Renko — новый «кирпич», когда минутное закрытие ушло на размер кирпича
  (1% цены начала месяца) от закрытия прошлого кирпича, разворот — на 2 кирпича. Кластер бара — все сделки внутри него
  (шаг уровня 0,1% цены открытия бара). POC — уровень с наибольшим объёмом, дельта = рыночные покупки − продажи.

СЕТАПЫ (шорт; лонг — зеркально):
  R  свеча закрылась НИЖЕ своего POC, красная, дельта < 0 → лимитка на 1 тик (0,01%) ниже POC (ждём возврата к POC).
  A  в верхней тени ≥ 30% объёма свечи, у свечи самый большой объём с начала дня, свеча ЗЕЛЁНАЯ (против сделки),
     POC в верхней тени → лимитка на 1 тик ниже POC.
  I  лесенка имбалансов ≥ 3 уровней (продажи ≥ 3× покупок по диагонали), объём ≥ 1,5× медианы 24 баров,
     свеча красная, дельта < 0 → вход по рынку на закрытии.
  N  свеча красная, дельта < 0, но закрыться ниже POC не смогла (close > POC) → стоп-ордер на пробой её лоя.
  Риск (до стопа) от 0,4% до 10% — меньше не берём: минутная свеча часто задевает и вход, и стоп.
  Лимитка / стоп-ордер живут 6 часов. СТОП — за хаем (лоем) сигнальной свечи. ТЕЙК — 1R / 2R / 3R. До 48 ч.
  Минутный путь цены; стоп и тейк в одной минуте — стоп. Комиссия 0,1% на круг.
УРОВНИ («сетапы работают только на уровнях»). Допуск — три варианта: 0,3%, 1% и «по ATR» (½ среднего диапазона
  часовой свечи за сутки — на спокойной монете узко, на дёрганой широко; основной). Свеча касается уровня, если
  уровень в пределах половины допуска от её хая/лоя. Уровни: хай/лой прошлого дня, хай/лой
  прошлой недели, POC/VAH/VAL прошлого дня (профиль по сделкам), последние 10 подтверждённых свингов 1h (5 баров
  с каждой стороны) и ПОДДЕРЖКА/СОПРОТИВЛЕНИЕ — цена, от которой разворачивались 2+ раза (свинги из последних 30
  в пределах допуска друг от друга). Для сравнения — все сигналы без уровней.
«на уровне» в основных таблицах — по ATR.
ТРЕНД (не знаем, как у автора — смотрим все варианты): по EMA 50 баров (цена выше растущей EMA — вверх).
MODE=coin (SYMBOL) → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import footprint as FP

OUT = "results/rain"
SYMBOLS = FP.SYMBOLS
D0, D1 = FP.D0, FP.D1
H, MIN, DAY = 3_600_000, 60_000, 86_400_000
STEP = 0.001
TICK = 0.0001
WAIT = 6 * H
HOLD = 48 * H
FEE = 0.1
RRS = (1, 2, 3)
TOLS = {"0,3%": 0.003, "1%": 0.01, "по ATR": None}   # допуск уровня; касание — половина допуска
RENKO = 0.01


def bar_feats(p, usd, m, o, c=None):
    hi, lo = p.max(), p.min()
    c = p[-1] if c is None else c
    hi, lo = max(hi, o, c), min(lo, o, c)
    step = o * STEP
    lv = np.floor(p / step).astype(np.int64)
    base = lv.min()
    n = int(lv.max() - base + 1)
    bid = np.bincount(lv - base, weights=usd * m, minlength=n)
    ask = np.bincount(lv - base, weights=usd * ~m, minlength=n)
    tot = bid + ask
    vol = tot.sum()
    poc = (base + int(np.argmax(tot)) + 0.5) * step
    centers = (base + np.arange(n) + 0.5) * step
    up_w = tot[centers > max(o, c)].sum() / vol if vol else 0
    lo_w = tot[centers < min(o, c)].sum() / vol if vol else 0
    upd = (ask[1:] >= 3 * bid[:-1]) & (ask[1:] > 0)
    dnd = (bid[:-1] >= 3 * ask[1:]) & (bid[:-1] > 0)

    def run(x):
        best = cur = 0
        for v in x:
            cur = cur + 1 if v else 0
            best = max(best, cur)
        return best

    return {"o": o, "h": hi, "l": lo, "c": c, "vol": vol, "delta": ask.sum() - bid.sum(), "poc": poc,
            "up_w": up_w, "lo_w": lo_w, "st_up": run(upd), "st_dn": run(dnd)}


def day_profile(p, usd):
    lo, hi = p.min(), p.max()
    if not hi > lo:
        return None
    rows = 300
    w = (hi - lo) / rows
    idx = np.clip(((p - lo) / w).astype(int), 0, rows - 1)
    vol = np.bincount(idx, weights=usd, minlength=rows)
    k = int(np.argmax(vol))
    up, dn, tot = k, k, vol[k]
    while tot < 0.7 * vol.sum():
        a = vol[up + 1] if up + 1 < rows else -1
        b = vol[dn - 1] if dn - 1 >= 0 else -1
        if a >= b:
            up += 1
            tot += a
        else:
            dn -= 1
            tot += b
    return lo + (k + 0.5) * w, lo + (up + 1) * w, lo + dn * w      # POC, VAH, VAL


def run_coin():
    sym = os.environ["SYMBOL"]
    days = [D0 + dt.timedelta(days=i) for i in range((D1 - D0).days + 1)]
    bars = {"1h": [], "renko": []}
    mins = []                                   # (t, h, l, c) по минутам
    dstats = []                                 # дневные: день, хай, лой, POC, VAH, VAL
    rk = {"last": None, "dir": 0, "size": None, "month": None, "buf": []}

    def renko_day(p, usd, m, t):
        mk = t // MIN
        cut = np.flatnonzero(np.diff(mk)) + 1
        starts, ends = np.r_[0, cut], np.r_[cut, len(t)]
        i0 = 0                                  # начало ещё не отданных в кирпич сделок этого дня
        for a, b in zip(starts, ends):
            px = p[b - 1]
            mon = pd.Timestamp(t[a], unit="ms").strftime("%Y-%m")
            if rk["month"] != mon or rk["size"] is None:
                rk["month"], rk["size"] = mon, px * RENKO
            if rk["last"] is None:
                rk["last"] = px
                i0 = b
                continue
            s, last, d = rk["size"], rk["last"], rk["dir"]
            new = None
            if d >= 0 and px >= last + s:
                k = int((px - last) // s)
                new, nd = last + k * s, 1
            elif d <= 0 and px <= last - s:
                k = int((last - px) // s)
                new, nd = last - k * s, -1
            elif d == 1 and px <= last - 2 * s:
                k = int((last - px) // s)
                new, nd = last - k * s, -1
            elif d == -1 and px >= last + 2 * s:
                k = int((px - last) // s)
                new, nd = last + k * s, 1
            if new is None:
                continue
            seg = [x for x in rk["buf"]] + [(p[i0:b], usd[i0:b], m[i0:b])]
            pp = np.concatenate([x[0] for x in seg])
            uu = np.concatenate([x[1] for x in seg])
            mm = np.concatenate([x[2] for x in seg])
            rk["buf"] = []
            i0 = b
            if len(pp) >= 20:
                f = bar_feats(pp, uu, mm, last, new)
                f["t"] = int(t[b - 1])
                bars["renko"].append(f)
            rk["last"], rk["dir"] = new, nd
        if i0 < len(t):
            rk["buf"].append((p[i0:], usd[i0:], m[i0:]))

    with ThreadPoolExecutor(4) as ex:
        for n, (d, x) in enumerate(zip(days, ex.map(lambda d: FP.day_trades(sym, d), days))):
            if n % 50 == 0:
                print(sym, n, "/", len(days), flush=True)
            if x is None:
                continue
            p, usd, t, m = x
            order = np.argsort(t, kind="stable")
            p, usd, t, m = p[order], usd[order], t[order], m[order]
            key = t // H
            cut = np.flatnonzero(np.diff(key)) + 1
            for a, b in zip(np.r_[0, cut], np.r_[cut, len(t)]):
                if b - a < 20:
                    continue
                f = bar_feats(p[a:b], usd[a:b], m[a:b], p[a])
                f["t"] = int((key[a] + 1) * H)
                bars["1h"].append(f)
            mk = t // MIN
            g = pd.DataFrame({"k": mk, "p": p}).groupby("k").p.agg(["max", "min", "last"])
            mins.append(np.c_[g.index.to_numpy() * MIN, g["max"], g["min"], g["last"]])
            pr = day_profile(p, usd)
            if pr:
                dstats.append((d, p.max(), p.min()) + pr)
            renko_day(p, usd, m, t)

    M = np.vstack(mins)
    D = pd.DataFrame(dstats, columns=["день", "хай", "лой", "POC", "VAH", "VAL"])
    D["неделя"] = pd.to_datetime(D["день"]).dt.to_period("W")
    W = D.groupby("неделя").agg(wh=("хай", "max"), wl=("лой", "min"))
    trades = []
    for tf, B in bars.items():
        B = pd.DataFrame(B).sort_values("t").reset_index(drop=True)
        trades += signals(sym, tf, B, D, W, bars["1h"], M)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(trades).to_csv(f"{OUT}/parts/{sym}.csv.gz", index=False)
    print(sym, "сделок", len(trades))


def levels_at(t, D, W, piv_t, piv_p, tol):
    d = pd.Timestamp(t - 1, unit="ms").date()
    prev = D[D["день"] < d].tail(1)
    out = {}
    if len(prev):
        r = prev.iloc[0]
        out["день хай/лой"] = [r["хай"], r["лой"]]
        out["профиль дня"] = [r["POC"], r["VAH"], r["VAL"]]
    wk = pd.Timestamp(d).to_period("W") - 1
    if wk in W.index:
        out["неделя хай/лой"] = [W.loc[wk, "wh"], W.loc[wk, "wl"]]
    j = np.searchsorted(piv_t, t, side="right")
    if j:
        out["свинги"] = list(piv_p[max(0, j - 10):j])
        last = piv_p[max(0, j - 30):j]
        sr = [x for k, x in enumerate(last) if any(abs(y / x - 1) <= tol for q, y in enumerate(last) if q != k)]
        out["поддержка/сопротивление (2+ касания)"] = sr
    return out


def signals(sym, tf, B, D, W, h1, M):
    if len(B) < 100:
        return []
    h1 = pd.DataFrame(h1).sort_values("t").reset_index(drop=True)
    hh, ll, ht = h1.h.to_numpy(), h1.l.to_numpy(), h1.t.to_numpy()
    piv = []
    for j in range(5, len(h1) - 5):
        if hh[j] == hh[j - 5:j + 6].max():
            piv.append((ht[j + 5], hh[j]))
        if ll[j] == ll[j - 5:j + 6].min():
            piv.append((ht[j + 5], ll[j]))
    piv.sort()
    atr_h = pd.Series((hh - ll) / h1.c.to_numpy()).rolling(24, min_periods=12).mean().to_numpy()
    piv_t = np.array([x[0] for x in piv], dtype=np.int64)
    piv_p = np.array([x[1] for x in piv])
    o, h, l, c = (B[x].to_numpy() for x in ("o", "h", "l", "c"))
    vol, dl, poc = B.vol.to_numpy(), B.delta.to_numpy(), B.poc.to_numpy()
    upw, low_w, stu, std = B.up_w.to_numpy(), B.lo_w.to_numpy(), B.st_up.to_numpy(), B.st_dn.to_numpy()
    t = B.t.to_numpy().astype(np.int64)
    ema = pd.Series(c).ewm(span=50, adjust=False).mean().to_numpy()
    med = pd.Series(vol).rolling(24, min_periods=12).median().shift(1).to_numpy()
    dayk = t // DAY
    vmax_day = pd.Series(vol).groupby(dayk).cummax().to_numpy()
    mt, mh, ml, mc = M[:, 0].astype(np.int64), M[:, 1], M[:, 2], M[:, 3]
    out = []
    for i in range(55, len(B)):
        trend = 1 if (c[i] > ema[i] and ema[i] > ema[i - 5]) else (-1 if (c[i] < ema[i] and ema[i] < ema[i - 5]) else 0)
        red, green = c[i] < o[i], c[i] > o[i]
        cand = []
        if c[i] < poc[i] and red and dl[i] < 0:
            cand.append(("R", -1, "limit", poc[i] * (1 - TICK)))
        if c[i] > poc[i] and green and dl[i] > 0:
            cand.append(("R", 1, "limit", poc[i] * (1 + TICK)))
        dayvol = vol[i] >= vmax_day[i]
        if upw[i] >= 0.3 and dayvol and green and poc[i] > max(o[i], c[i]):
            cand.append(("A", -1, "limit", poc[i] * (1 - TICK)))
        if low_w[i] >= 0.3 and dayvol and red and poc[i] < min(o[i], c[i]):
            cand.append(("A", 1, "limit", poc[i] * (1 + TICK)))
        hv = med[i] == med[i] and vol[i] >= 1.5 * med[i]
        if std[i] >= 3 and hv and red and dl[i] < 0:
            cand.append(("I", -1, "market", c[i]))
        if stu[i] >= 3 and hv and green and dl[i] > 0:
            cand.append(("I", 1, "market", c[i]))
        if red and dl[i] < 0 and c[i] > poc[i]:
            cand.append(("N", -1, "stop", l[i] * (1 - TICK)))
        if green and dl[i] > 0 and c[i] < poc[i]:
            cand.append(("N", 1, "stop", h[i] * (1 + TICK)))
        if not cand:
            continue
        ja = int(np.searchsorted(ht, t[i], side="right")) - 1
        atr = atr_h[ja] if ja >= 0 and atr_h[ja] == atr_h[ja] else 0.01
        flags = {}
        for vn, tv in TOLS.items():
            tol = tv if tv is not None else 0.5 * atr          # по ATR: допуск = ½ среднего диапазона часовой свечи
            lv = levels_at(int(t[i]), D, W, piv_t, piv_p, tol)
            tt = tol / 2
            touch = {k: any(l[i] * (1 - tt) <= x <= h[i] * (1 + tt) for x in v) for k, v in lv.items()}
            flags[f"уровень[{vn}]"] = any(touch.values())
            flags.update({f"ур[{vn}]: {k}": v for k, v in touch.items()})
        flags["уровень"] = flags["уровень[по ATR]"]
        for name, side, kind, entry in cand:
            stop = h[i] * 1.0005 if side < 0 else l[i] * 0.9995
            risk = abs(stop / entry - 1) * 100
            if not (0.4 <= risk <= 10) or (side < 0 and entry >= stop) or (side > 0 and entry <= stop):
                continue
            j0 = int(np.searchsorted(mt, t[i]))
            fill = None
            if kind == "market":
                fill = j0
            else:
                jw = int(np.searchsorted(mt, t[i] + WAIT))
                for j in range(j0, min(jw, len(mt))):
                    if kind == "limit" and ((side < 0 and mh[j] >= entry) or (side > 0 and ml[j] <= entry)):
                        fill = j
                        break
                    if kind == "stop" and ((side < 0 and ml[j] <= entry) or (side > 0 and mh[j] >= entry)):
                        fill = j
                        break
                    if (side < 0 and mh[j] >= stop) or (side > 0 and ml[j] <= stop):
                        break                    # стоп задет раньше входа — сигнал отменяется
            row = {"symbol": sym, "tf": tf, "t": int(t[i]), "сетап": name, "сторона": side,
                   "тренд": "по тренду" if trend == side else ("против" if trend == -side else "нет"),
                   "риск %": round(risk, 3), "сработал": fill is not None,
                   "ATR 1h %": round(atr * 100, 2), **flags}
            if fill is not None:
                je = int(np.searchsorted(mt, mt[fill] + HOLD))
                for rr in RRS:
                    tp = entry * (1 + side * rr * risk / 100)
                    res = None
                    for j in range(fill, min(je, len(mt))):
                        if (side < 0 and mh[j] >= stop) or (side > 0 and ml[j] <= stop):
                            res = -risk
                            break
                        if j > fill and ((side < 0 and ml[j] <= tp) or (side > 0 and mh[j] >= tp)):
                            res = rr * risk
                            break
                    if res is None:
                        last = mc[min(je, len(mt)) - 1]
                        res = side * (last / entry - 1) * 100
                    row[f"{rr}R %"] = res - FEE
                    row[f"{rr}R в R"] = (res - FEE) / risk
            out.append(row)
    return out


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/*.csv.gz"))
    A = A[A["сработал"]].copy()
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year.astype(str)
    all_lvl = [c for c in A.columns if c.startswith("ур[") or c.startswith("уровень")]
    lvl_cols = [c for c in A.columns if c.startswith("ур[по ATR]: ")]
    for c in all_lvl:
        A[c] = A[c].fillna(False).astype(bool)

    def st(x):
        r = {"n": len(x)}
        for rr in RRS:
            v = x[f"{rr}R %"]
            r[f"{rr}R: тейков"] = f"{(x[f'{rr}R в R'] > rr - 0.2).mean() * 100:.0f}%" if len(x) else ""
            r[f"{rr}R: ср. в R"] = round(x[f"{rr}R в R"].mean(), 3) if len(x) else np.nan
            r[f"{rr}R: ср. %"] = round(v.mean(), 3) if len(x) else np.nan
        return r

    out = ["# RAIN: R / A / I / N на кластерах Binance (2025–2026)", "", __doc__.strip(), "",
           f"Сработавших сделок: {len(A)}; монет: {A.symbol.nunique()}.", "",
           "«ср. в R» — средний итог сделки в единицах риска (стоп = −1R) после комиссии; > 0 — стратегия в плюсе.",
           "Безубыточность (без комиссии): 1R — 50% тейков, 2R — 33%, 3R — 25%.", ""]
    for tf in ("1h", "renko"):
        rows = []
        for s in ("R", "A", "I", "N"):
            for lvl in ("все", "на уровне", "не на уровне"):
                x = A[(A.tf == tf) & (A["сетап"] == s)]
                if lvl == "на уровне":
                    x = x[x["уровень"]]
                elif lvl == "не на уровне":
                    x = x[~x["уровень"]]
                for yr in ("все", "2025", "2026"):
                    y = x if yr == "все" else x[x["год"] == yr]
                    rows.append({"сетап": s, "уровень": lvl, "год": yr, **st(y)})
        out += [f"## {tf}: сетапы, на уровне и без", "", pd.DataFrame(rows).to_markdown(index=False), ""]
        rows = []
        for s in ("R", "A", "I", "N"):
            x = A[(A.tf == tf) & (A["сетап"] == s) & A["уровень"]]
            for tr in ("по тренду", "против", "нет"):
                y = x[x["тренд"] == tr]
                rows.append({"сетап": s, "тренд": tr, **st(y)})
            for side, nm in ((1, "лонг"), (-1, "шорт")):
                y = x[x["сторона"] == side]
                rows.append({"сетап": s, "тренд": f"[{nm}]", **st(y)})
            for c in lvl_cols:
                y = x[x[c]]
                rows.append({"сетап": s, "тренд": f"уровень: {c.split(': ', 1)[1]}", **st(y)})
        vr = []
        for s_ in ("R", "A", "I", "N"):
            for vn in TOLS:
                for yr in ("все", "2025", "2026"):
                    x = A[(A.tf == tf) & (A["сетап"] == s_) & A[f"уровень[{vn}]"]]
                    if yr != "все":
                        x = x[x["год"] == yr]
                    vr.append({"сетап": s_, "допуск уровня": vn, "год": yr, **st(x)})
                y = A[(A.tf == tf) & (A["сетап"] == s_) & A[f"ур[{vn}]: поддержка/сопротивление (2+ касания)"]]
                vr.append({"сетап": s_, "допуск уровня": f"{vn}: только поддержка/сопротивление", "год": "все", **st(y)})
        out += [f"## {tf}: какой допуск уровня лучше (0,3% / 1% / по ATR)", "", pd.DataFrame(vr).to_markdown(index=False), ""]
        out += [f"## {tf}: на уровне — по тренду / против, лонг / шорт, тип уровня", "",
                pd.DataFrame(rows).to_markdown(index=False), ""]
        rows = []
        for s in ("R", "A", "I", "N"):
            x = A[(A.tf == tf) & (A["сетап"] == s) & A["уровень"]]
            pos = sum(1 for _, g in x.groupby("symbol") if len(g) >= 10 and g["2R в R"].mean() > 0)
            tot = sum(1 for _, g in x.groupby("symbol") if len(g) >= 10)
            rows.append({"сетап": s, "монет в плюсе (2R, на уровне, ≥10 сделок)": f"{pos} из {tot}"})
        out += [pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/rain_trades.csv.gz", index=False)
    with open(f"{OUT}/rain_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), run_coin)()
