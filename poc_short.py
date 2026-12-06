"""
Шорт по POC свечи 4h — зеркало poc_long.py (идея Анастасии 06.12.2026). Все USDT-фьючерсы, 2022–2026.

СИГНАЛ (4h-свеча, после закрытия):
  • свеча красная (close < open);
  • POC в ВЕРХНИХ 20% свечи (середина 5-минутки с наибольшим объёмом) и закрытие НИЖЕ POC;
  • объём выше среднего за 20 прошлых свечей (варианты ×1, ×2, ×3, ×5);
  • свеча ВЫШЕ VWMA 50: основной вариант — закрытие выше; строгий — вся свеча (лой) выше; для сравнения — без условия.
Монеты: оборот за 24 ч ≥ $20M.
ВХОДЫ И ВЫХОДЫ (по 5m; стоп и тейк в одной свече — стоп; комиссия 0,1%; не дольше 10 дней):
  «стоп за хаем 1R/2R/3R» — шорт по закрытию, стоп над хаем свечи;
  «рынок 4,3/8,6», «рынок 4,3/17,2» — шорт по закрытию, стоп +4,3%, тейк −8,6% / −17,2%;
  «POC 4,3/8,6», «POC 4,3/17,2» — условный ордер на POC − 0,05% (ждём отскока вверх к POC), живёт 4 ч.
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
import poc_long as PL
import supertrend as ST
import tradfi
import vp_break as VB

OUT = os.environ.get("OUT_DIR", "results/poc_short")
FROM = os.environ.get("FROM", "2022-01-01")
TO = os.environ.get("TO", "2027-01-01")
VB.D0 = (pd.Timestamp(FROM) - pd.Timedelta(days=31)).date().replace(day=1)
T0, T1 = pd.Timestamp(FROM).value // 10**6, pd.Timestamp(TO).value // 10**6
M5, H4 = 300_000, 14_400_000
FEE, HOLD, WAIT, MIN_TURN = 0.1, 10 * 288, 48, 20e6
EXITS = ["стоп за хаем 1R", "стоп за хаем 2R", "стоп за хаем 3R", "рынок 4,3/8,6", "рынок 4,3/17,2",
         "POC 4,3/8,6", "POC 4,3/17,2"]
first = PL.first


def trade(h, l, c, i0, entry, stop, take):
    """Шорт, проверка с бара i0. (pnl %, бар выхода)."""
    e = min(len(c), i0 + HOLD)
    if i0 >= e:
        return np.nan, i0
    js = first(h[i0:e] >= stop)
    jt = first(l[i0:e] <= take)
    if js >= 0 and (jt < 0 or js <= jt):
        return (1 - stop / entry) * 100 - FEE, i0 + js
    if jt >= 0:
        return (1 - take / entry) * 100 - FEE, i0 + jt
    return (1 - c[e - 1] / entry) * 100 - FEE, e - 1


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
    rows4 = []
    for a, b in zip(np.r_[0, cut], np.r_[cut, len(t)]):
        if b - a < 36:
            continue
        j = a + int(np.argmax(v[a:b]))
        rows4.append((int(g[a] * H4), o[a], h[a:b].max(), l[a:b].min(), c[b - 1], v[a:b].sum(), qv[a:b].sum(),
                      (h[j] + l[j]) / 2, b))
    C = pd.DataFrame(rows4, columns=["t", "o", "h", "l", "c", "vol", "qv", "poc", "end"])
    C["vavg20"] = C.vol.rolling(20).mean().shift(1)
    C["vwma50"] = (C.c * C.vol).rolling(50).sum() / C.vol.rolling(50).sum()
    C["turn24"] = C.qv.rolling(6).sum()
    C["pocpos"] = (C.poc - C.l) / (C.h - C.l).replace(0, np.nan)
    sig = C[(C.t >= T0) & (C.t < T1) & (C.c < C.o) & (C.pocpos >= 0.8) & (C.c < C.poc) & (C.vol > C.vavg20)
            & (C.turn24 >= MIN_TURN)]
    out = []
    for r in sig.itertuples(index=False):
        i0 = int(r.end)
        if i0 >= len(c):
            continue
        e = r.c
        row = {"symbol": sym, "t": int(r.t + H4), "объём ×": r.vol / r.vavg20, "оборот 24ч $": r.turn24,
               "POC в свече %": round(r.pocpos * 100, 1), "свеча %": round((r.c / r.o - 1) * 100, 2),
               "закрытие выше VWMA50": bool(r.c > r.vwma50), "вся свеча выше VWMA50": bool(r.l > r.vwma50)}
        stop = r.h * 1.0005
        risk = (stop / e - 1) * 100
        row["риск до хая %"] = round(risk, 2)
        for R in (1, 2, 3):
            p, j = trade(h, l, c, i0, e, stop, e * (1 - R * risk / 100)) if risk > 0.2 else (np.nan, i0)
            row[f"стоп за хаем {R}R"], row[f"стоп за хаем {R}R выход"] = p, int(t[min(j, len(t) - 1)]) + M5
        for tk, nm in ((8.6, "4,3/8,6"), (17.2, "4,3/17,2")):
            p, j = trade(h, l, c, i0, e, e * 1.043, e * (1 - tk / 100))
            row[f"рынок {nm}"], row[f"рынок {nm} выход"] = p, int(t[min(j, len(t) - 1)]) + M5
            lvl = r.poc * 0.9995
            jf = first(h[i0:i0 + WAIT] >= lvl)
            if jf >= 0:
                p, j = trade(h, l, c, i0 + jf + 1, lvl, lvl * 1.043, lvl * (1 - tk / 100))
                if h[i0 + jf] >= lvl * 1.043:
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


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year.astype(str)
    years = sorted(A["год"].unique())
    MA = {"закрытие выше VWMA50": A["закрытие выше VWMA50"].fillna(False).astype(bool),
          "вся свеча выше VWMA50": A["вся свеча выше VWMA50"].fillna(False).astype(bool),
          "без условия VWMA": pd.Series(True, index=A.index)}
    out = ["# Шорт: красная 4h-свеча, POC в верхних 20%, объём выше среднего, свеча выше VWMA 50", "",
           __doc__.strip(), "", f"Сигналов (объём > ×1): {len(A)}, монет: {A.symbol.nunique()}.", "",
           "Ячейка: средний итог сделки в % цены после комиссии (без плеча) / число сделок.", ""]
    for ma, mm in MA.items():
        rows = []
        for vm in (1, 2, 3, 5):
            x = A[mm & (A["объём ×"] > vm)]
            for ex_ in EXITS:
                r = {"объём >": f"×{vm}", "выход": ex_}
                for yr in years + ["все"]:
                    y = (x if yr == "все" else x[x["год"] == yr])[ex_].dropna()
                    r[yr] = f"{y.mean():+.2f} / {len(y)}" if len(y) else ""
                rows.append(r)
        out += [f"## {ma}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    best = A[MA["закрытие выше VWMA50"] & (A["объём ×"] > 3)].dropna(subset=["POC 4,3/17,2"]).copy()
    best["кв"] = pd.to_datetime(best.t, unit="ms").dt.to_period("Q").astype(str)
    q = best.groupby("кв")["POC 4,3/17,2"].agg(["size", "mean"]).round(2)
    out += ["## Зеркало лучшего лонга: закрытие выше VWMA 50, объём > ×3, POC 4,3/17,2 — по кварталам", "",
            q.T.to_markdown() if len(q) else "нет сделок", ""]
    rows = []
    for yr in years:
        for vm in (2, 3):
            for ex_ in ("POC 4,3/17,2", "POC 4,3/8,6", "рынок 4,3/17,2", "рынок 4,3/8,6"):
                x = A[MA["закрытие выше VWMA50"] & (A["объём ×"] > vm) & (A["год"] == yr)]
                rows.append({"год": yr, "объём >": f"×{vm}", "выход": ex_, **PL.deposit(x, ex_, f"{yr}-01-01")})
    out += ["## Депозит $100, 4 слота, x2 (закрытие выше VWMA 50)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/poc_short_all.csv.gz", index=False)
    with open(f"{OUT}/poc_short_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
