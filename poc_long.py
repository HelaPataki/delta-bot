"""
Лонг по POC свечи 4h (идея Анастасии 06.12.2026). Все USDT-фьючерсы Binance (без акций/TradFi), 2025–2026.

СИГНАЛ (4h-свеча, после закрытия):
  • свеча зелёная (close > open);
  • POC в нижних 20% свечи (POC — середина 5-минутки с наибольшим объёмом внутри 4h-свечи; у LuxAlgo — 1-минутка,
    поэтому POC может немного отличаться) и закрытие выше POC;
  • объём свечи выше среднего за 20 прошлых 4h-свечей (варианты: ×1, ×2, ×3, ×5);
  • свеча НИЖЕ скользящей средней 50, взвешенной по объёму (VWMA 50 по закрытиям 4h, как на графике):
    основной вариант — закрытие ниже VWMA; строгий — вся свеча (хай) ниже; для сравнения — без этого условия.
Монеты: оборот за 24 ч ≥ $20M (группы $20–100M и ≥ $100M).
ВХОДЫ И ВЫХОДЫ (по 5m; стоп и тейк в одной свече — стоп; комиссия 0,1%; не дольше 10 дней):
  «рынок, стоп за лоем»  — вход по закрытию, стоп под лоем свечи, тейк 1R / 2R / 3R;
  «рынок 4,3/8,6» и «рынок 4,3/17,2» — вход по закрытию, стоп −4,3%, тейк +8,6% / +17,2% (как у дельта-лонга);
  «POC 4,3/8,6» и «POC 4,3/17,2» — условный ордер на POC + 0,05%, живёт 4 ч (как у дельта-лонга), те же стоп/тейк.
Проверка по годам: 2025 и 2026 отдельно. Депозит: $100, 4 слота, x2.
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import supertrend as ST
import tradfi
import vp_break as VB

OUT = os.environ.get("OUT_DIR", "results/poc_long")
FROM = os.environ.get("FROM", "2025-01-01")
TO = os.environ.get("TO", "2027-01-01")
VB.D0 = (pd.Timestamp(FROM) - pd.Timedelta(days=31)).date().replace(day=1)
T0 = pd.Timestamp(FROM).value // 10**6
T1 = pd.Timestamp(TO).value // 10**6
M5, H4 = 300_000, 14_400_000
FEE = 0.1
HOLD = 10 * 288
WAIT = 48
MIN_TURN = 20e6
EXITS = ["стоп за лоем 1R", "стоп за лоем 2R", "стоп за лоем 3R", "рынок 4,3/8,6", "рынок 4,3/17,2",
         "POC 4,3/8,6", "POC 4,3/17,2"]


def first(mask):
    i = int(np.argmax(mask))
    return i if mask.size and mask[i] else -1


def trade(h, l, c, i0, entry, stop, take):
    """Лонг с входом в конце бара i0-1 (то есть проверка с бара i0). Возвращает (pnl %, бар выхода)."""
    e = min(len(c), i0 + HOLD)
    if i0 >= e:
        return np.nan, i0
    hs, ls = h[i0:e], l[i0:e]
    js = first(ls <= stop)
    jt = first(hs >= take)
    if js >= 0 and (jt < 0 or js <= jt):
        return (stop / entry - 1) * 100 - FEE, i0 + js
    if jt >= 0:
        return (take / entry - 1) * 100 - FEE, i0 + jt
    return (c[e - 1] / entry - 1) * 100 - FEE, e - 1


def coin(sym):
    end = min(dt.datetime.now(dt.timezone.utc).date(), (pd.Timestamp(TO) + pd.Timedelta(days=40)).date())
    months = list(Hst.months(VB.D0, end))
    d1 = VB.monthly(sym, "1d", months)
    if d1 is None or d1["quote_volume"].max() < MIN_TURN:
        return []
    k = VB.monthly(sym, "5m", months)
    if k is None or len(k) < 5000:
        return []
    t = k.open_time.to_numpy().astype("int64")
    o, h, l, c, v, qv = (k[x].to_numpy(float) for x in ("open", "high", "low", "close", "volume", "quote_volume"))
    g = t // H4
    cut = np.flatnonzero(np.diff(g)) + 1
    starts, ends = np.r_[0, cut], np.r_[cut, len(t)]
    rows4 = []
    for a, b in zip(starts, ends):
        if b - a < 36:
            rows4.append(None)
            continue
        j = a + int(np.argmax(v[a:b]))
        rows4.append((int(g[a] * H4), o[a], h[a:b].max(), l[a:b].min(), c[b - 1], v[a:b].sum(), qv[a:b].sum(),
                      (h[j] + l[j]) / 2, b))
    C = pd.DataFrame([r for r in rows4 if r], columns=["t", "o", "h", "l", "c", "vol", "qv", "poc", "end"])
    C["vavg20"] = C.vol.rolling(20).mean().shift(1)
    C["vwma50"] = (C.c * C.vol).rolling(50).sum() / C.vol.rolling(50).sum()
    C["turn24"] = C.qv.rolling(6).sum()
    rng = (C.h - C.l).replace(0, np.nan)
    C["pocpos"] = (C.poc - C.l) / rng
    sig = C[(C.t >= T0) & (C.t < T1) & (C.c > C.o) & (C.pocpos <= 0.2) & (C.c > C.poc) & (C.vol > C.vavg20)
            & (C.turn24 >= MIN_TURN)]
    out = []
    for r in sig.itertuples(index=False):
        i0 = int(r.end)                                   # первый 5m-бар после закрытия свечи
        if i0 >= len(c):
            continue
        e = r.c
        row = {"symbol": sym, "t": int(r.t + H4), "объём ×": r.vol / r.vavg20, "оборот 24ч $": r.turn24,
               "POC в свече %": round(r.pocpos * 100, 1), "свеча %": round((r.c / r.o - 1) * 100, 2),
               "закрытие ниже VWMA50": bool(r.c < r.vwma50), "вся свеча ниже VWMA50": bool(r.h < r.vwma50)}
        stop = r.l * 0.9995
        risk = (1 - stop / e) * 100
        row["риск до лоя %"] = round(risk, 2)
        for R in (1, 2, 3):
            p, j = trade(h, l, c, i0, e, stop, e * (1 + R * risk / 100)) if risk > 0.2 else (np.nan, i0)
            row[f"стоп за лоем {R}R"], row[f"стоп за лоем {R}R выход"] = p, int(t[min(j, len(t) - 1)]) + M5
        for tk, nm in ((8.6, "4,3/8,6"), (17.2, "4,3/17,2")):
            p, j = trade(h, l, c, i0, e, e * (1 - 0.043), e * (1 + tk / 100))
            row[f"рынок {nm}"], row[f"рынок {nm} выход"] = p, int(t[min(j, len(t) - 1)]) + M5
            lvl = r.poc * 1.0005
            jf = first(l[i0:i0 + WAIT] <= lvl)
            if jf >= 0:
                p, j = trade(h, l, c, i0 + jf + 1, lvl, lvl * (1 - 0.043), lvl * (1 + tk / 100))
                if l[i0 + jf] <= lvl * (1 - 0.043):            # стоп задет в той же 5-минутке, что и вход
                    p, j = -4.3 - FEE, i0 + jf
                row[f"POC {nm}"], row[f"POC {nm} выход"] = p, int(t[min(j, len(t) - 1)]) + M5
            else:
                row[f"POC {nm}"], row[f"POC {nm} выход"] = np.nan, np.nan
        out.append(row)
    return out


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(ST.STABLE)][k_::n_]
    R = []

    def work(s):
        try:
            return coin(s)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(4) as ex:
        for n, r in enumerate(ex.map(work, syms)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(syms)}: сигналов {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def deposit(x, col, start, slots=4):
    x = x.dropna(subset=[col, col + " выход"]).sort_values(["t", "оборот 24ч $"], ascending=[True, False])
    if x.empty:
        return {"сделок": 0}
    eq, open_, busy, taken, peak, mdd, curve = 100.0, [], set(), 0, 100.0, 0.0, []

    def close_upto(tt):
        nonlocal eq, peak, mdd
        for o_ in sorted([o_ for o_ in open_ if o_[0] <= tt], key=lambda z: z[0]):
            eq += o_[3] * 2 * o_[2] / 100
            busy.discard(o_[1])
            open_.remove(o_)
            peak = max(peak, eq)
            mdd = max(mdd, (1 - eq / peak) * 100)
            curve.append((o_[0], eq))

    for tt, sym, pnl, ex in zip(x["t"], x["symbol"], x[col], x[col + " выход"]):
        close_upto(tt)
        if len(open_) >= slots or sym in busy or eq <= 1:
            continue
        open_.append((ex, sym, pnl, eq / slots))
        busy.add(sym)
        taken += 1
    close_upto(10**15)
    cv = pd.DataFrame(curve, columns=["t", "eq"])
    cv["m"] = pd.to_datetime(cv.t, unit="ms").dt.to_period("M")
    me = cv.groupby("m").eq.last()
    me = me.reindex(pd.period_range(pd.Timestamp(start).to_period("M"), me.index.max(), freq="M")).ffill().fillna(100)
    mret = me.pct_change().fillna(me.iloc[0] / 100 - 1) * 100
    return {"сделок": taken, "$100 → $": round(eq, 1), "макс. просадка %": round(mdd, 1),
            "месяцев в плюсе": f"{(mret > 0).sum()} из {len(mret)}"}


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year.astype(str)
    A["группа"] = np.where(A["оборот 24ч $"] >= 100e6, "≥ $100M", "$20–100M")
    global YEARS
    YEARS = sorted(A["год"].unique())
    out = [f"# Лонг: зелёная 4h-свеча, POC в нижних 20%, объём выше среднего ({FROM} … {TO})", "", __doc__.strip(), "",
           f"Сигналов (объём > ×1): {len(A)}, монет: {A.symbol.nunique()}.", "",
           "«ср. %» — средний итог сделки в % цены после комиссии (без плеча); «+%» — доля сделок в плюсе.",
           "Для «стоп за лоем» безубыточность без комиссии: 1R — 50% в плюсе, 2R — 33%, 3R — 25%.", ""]
    MA = {"закрытие ниже VWMA50": A["закрытие ниже VWMA50"].fillna(False).astype(bool),
          "вся свеча ниже VWMA50": A["вся свеча ниже VWMA50"].fillna(False).astype(bool),
          "без условия VWMA": A.index == A.index}
    rows = []
    for ma, mm in MA.items():
      for vm in (1, 2, 3, 5):
        for yr in ["все"] + YEARS:
            for grp in ("все", "$20–100M", "≥ $100M"):
                x = A[(A["объём ×"] > vm) & mm]
                if yr != "все":
                    x = x[x["год"] == yr]
                if grp != "все":
                    x = x[x["группа"] == grp]
                r = {"VWMA 50": ma, "объём >": f"×{vm}", "год": yr, "монеты": grp, "n": len(x)}
                for ex_ in EXITS:
                    v = x[ex_].dropna()
                    r[f"{ex_}: ср. %"] = round(v.mean(), 2) if len(v) else np.nan
                    r[f"{ex_}: +%"] = round((v > 0).mean() * 100) if len(v) else np.nan
                rows.append(r)
    T = pd.DataFrame(rows)
    out += ["## Средний итог сделки", "", T.to_markdown(index=False), ""]
    out += [f"Для сравнения — медианный риск до лоя свечи: {A['риск до лоя %'].median():.2f}%.", ""]
    rows = []
    for ma in ("закрытие ниже VWMA50", "вся свеча ниже VWMA50"):
      for vm in (1, 3):
        for yr, start in ((y, f"{y}-01-01") for y in YEARS):
            for ex_ in EXITS:
                x = A[(A["объём ×"] > vm) & (A["год"] == yr) & MA[ma]]
                rows.append({"VWMA 50": ma, "объём >": f"×{vm}", "год": yr, "выход": ex_, **deposit(x, ex_, start)})
    out += ["## Депозит $100, 4 слота, x2", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    best = A[A["закрытие ниже VWMA50"].fillna(False).astype(bool) & (A["объём ×"] > 3)].copy()
    best["кв"] = pd.to_datetime(best.t, unit="ms").dt.to_period("Q").astype(str)
    rows = []
    for ex_ in ("POC 4,3/17,2", "POC 4,3/8,6", "рынок 4,3/17,2"):
        y = best.dropna(subset=[ex_])
        for k, g in list(y.groupby("год")) + [("все", y)]:
            if not len(g):
                continue
            rows.append({"выход": ex_, "год": k, "сделок": len(g), "ср. %": round(g[ex_].mean(), 2),
                         "в плюсе %": round((g[ex_] > 0).mean() * 100)})
    q = best.dropna(subset=["POC 4,3/17,2"]).groupby("кв")["POC 4,3/17,2"].agg(["size", "mean"]).round(2)
    out += ["## Главный вариант: закрытие ниже VWMA 50, объём > ×3", "", pd.DataFrame(rows).to_markdown(index=False), "",
            "### POC 4,3/17,2 по кварталам", "", q.T.to_markdown(), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/poc_long_all.csv.gz", index=False)
    with open(f"{OUT}/poc_long_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
