"""
Памп: спот или фьючерсы? Шорт «пустых» пампов. 09.12.2026.

ПАМП — 4h-свеча фьючерса Binance (USDT), цена за 24 ч ≥ +20%, оборот фьючерса за 24 ч ≥ $10M, у монеты есть спот
  на Binance; по монете не чаще раза в 72 ч. 2021-01 — 2026-11.
ПРИЗНАКИ за 24 ч пампа:
  доля спота = оборот спота / оборот фьючерса; дельта спота и фьючерса (рыночные покупки − продажи, % оборота);
  разница дельт (фьючерс − спот); премия фьючерса к споту на закрытии, %; рост OI за 24 ч (metrics), %;
  откат от максимума 24 ч, %.
ИСХОД — шорт по открытию следующего часа: что с ценой через 1 / 3 / 7 дней, и сделки стоп/тейк (5/10/15 % × 5/10/15/20 %,
  держать до 7 дней, часовые свечи, стоп и тейк в одном часе — стоп; комиссия 0,1%, фандинг не учтён).
ПРАВИЛА подбираем на 2021–2024, проверяем на 2025–2026. MODE=shard → combine.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import product

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL
import tradfi
import vp_break as VB

OUT = "results/spot_perp"
H = 3_600_000
D0, D1 = dt.date(2021, 1, 1), dt.date(2026, 11, 30)
PUMP, TURN, GAP = 20.0, 10e6, 72 * H
STOPS, TAKES, HOLD = (5, 10, 15), (5, 10, 15, 20), 7 * 24 * H
FEE = 0.1


def spot_1h(sym):
    parts = []
    for m in Hst.months(D0, D1):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/spot/monthly/klines/{sym}/1h/{sym}-1h-{m:%Y-%m}.zip")
        if f is None:
            continue
        f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :11].astype(float)
        f.columns = ["t", "o", "h", "l", "c", "v", "ct", "qv", "n", "tb", "tbq"]
        f.loc[f.t > 1e14, "t"] //= 1000                    # с 2025 спот в микросекундах
        parts.append(f[["t", "c", "qv", "tbq"]])
    if not parts:
        return None
    return pd.concat(parts).drop_duplicates("t").sort_values("t").set_index("t")


def coin(sym):
    s = spot_1h(sym)
    if s is None or len(s) < 500:
        return []
    k = VB.monthly(sym, "1h", Hst.months(D0, D1))
    if k is None or len(k) < 500:
        return []
    k = k.set_index(k.open_time.astype("int64"))
    t = k.index.to_numpy()
    c, hi, lo, op = k.close.to_numpy(), k.high.to_numpy(), k.low.to_numpy(), k.open.to_numpy()
    qv, tbq = k.quote_volume.to_numpy(), k.taker_buy_quote_volume.to_numpy()
    cq, ctb = np.concatenate([[0], np.cumsum(qv)]), np.concatenate([[0], np.cumsum(tbq)])
    sq = s.qv.reindex(t).fillna(0).to_numpy()
    stb = s.tbq.reindex(t).fillna(0).to_numpy()
    sc = s.c.reindex(t).ffill().to_numpy()
    csq, cstb = np.concatenate([[0], np.cumsum(sq)]), np.concatenate([[0], np.cumsum(stb)])
    rows, last = [], -10**18
    for i in range(24, len(t) - 1):
        T = t[i] + H                                         # закрытие часа i
        if T % (4 * H) or T - last < GAP:
            continue
        if t[i - 24] != t[i] - 24 * H:
            continue
        ret = (c[i] / c[i - 24] - 1) * 100
        turn = cq[i + 1] - cq[i - 23]
        if ret < PUMP or turn < TURN:
            continue
        spot_q = csq[i + 1] - csq[i - 23]
        if spot_q <= 0:
            continue
        last = T
        pd_ = (2 * (ctb[i + 1] - ctb[i - 23]) - turn) / turn * 100
        sd = (2 * (cstb[i + 1] - cstb[i - 23]) - spot_q) / spot_q * 100
        hi24 = hi[i - 23:i + 1].max()
        row = {"монета": sym, "T": int(T), "год": pd.Timestamp(int(T), unit="ms").year, "рост 24ч %": ret,
               "оборот фьюч $M": turn / 1e6, "доля спота": spot_q / turn, "дельта фьюч %": pd_, "дельта спот %": sd,
               "разница дельт": pd_ - sd, "премия %": (c[i] / sc[i] - 1) * 100 if sc[i] == sc[i] and sc[i] > 0 else np.nan,
               "откат от макс %": (c[i] / hi24 - 1) * 100}
        e = op[i + 1]
        j_end = int(np.searchsorted(t, t[i + 1] + HOLD))
        for d in (1, 3, 7):
            j = int(np.searchsorted(t, t[i + 1] + d * 24 * H)) - 1
            row[f"шорт {d}д %"] = (1 - c[min(j, len(c) - 1)] / e) * 100 - FEE
        hh, ll, cc = hi[i + 1:j_end], lo[i + 1:j_end], c[i + 1:j_end]
        if len(cc) < 24:
            continue
        for sl, tp in product(STOPS, TAKES):
            a = np.nonzero(hh >= e * (1 + sl / 100))[0]
            b = np.nonzero(ll <= e * (1 - tp / 100))[0]
            ia, ib = (a[0] if len(a) else 10**9), (b[0] if len(b) else 10**9)
            r = -sl if ia <= ib and ia < 10**9 else tp if ib < 10**9 else (1 - cc[-1] / e) * 100
            row[f"с{sl}/т{tp}"] = r - FEE
        rows.append(row)
    if rows:                                                 # рост OI за 24 ч — только для дней пампов
        days = set()
        for r in rows:
            d = dt.datetime.fromtimestamp(r["T"] / 1000, dt.timezone.utc).date()
            days |= {d, d - dt.timedelta(days=1), d - dt.timedelta(days=2)}
        met = PL.metrics(sym, days)
        if met is not None and len(met):
            oi = PL.AsOf(met, "oi")
            for r in rows:
                a, b = oi.at(r["T"], 2 * H), oi.at(r["T"] - 24 * H, 2 * H)
                r["OI 24ч %"] = (a / b - 1) * 100 if np.isfinite(a) and np.isfinite(b) and b else np.nan
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI][k_::n_]
    R = []

    def work(s):
        try:
            return coin(s)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(work, syms)):
            R += r
            if n % 25 == 0:
                print(f"{n}/{len(syms)}: {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


FEATS = {"доля спота": [0, 0.1, 0.2, 0.35, 0.6, 1, 100],
         "разница дельт": [-100, -10, -3, 3, 10, 100],
         "дельта спот %": [-100, -5, 0, 3, 8, 100],
         "премия %": [-100, -0.3, 0, 0.3, 1, 100],
         "OI 24ч %": [-100, 0, 20, 50, 100, 10000],
         "откат от макс %": [-100, -15, -8, -3, 1]}


def table(A, col, bins):
    x = A.dropna(subset=[col]).copy()
    x["к"] = pd.cut(x[col], bins)
    rows = []
    for k, g in x.groupby("к", observed=True):
        r = {col: str(k), "пампов": len(g)}
        for per, gg in (("2021–24", g[g["год"] <= 2024]), ("2025–26", g[g["год"] >= 2025])):
            r[f"{per}: n"] = len(gg)
            r[f"{per}: шорт 3д %"] = round(gg["шорт 3д %"].mean(), 2) if len(gg) else None
            r[f"{per}: с10/т15 %"] = round(gg["с10/т15"].mean(), 2) if len(gg) else None
        rows.append(r)
    return pd.DataFrame(rows).to_markdown(index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    IS, OOS = A[A["год"] <= 2024], A[A["год"] >= 2025]
    sims = [c for c in A.columns if c.startswith("с") and "/т" in c]
    out = ["# Памп: спот или фьючерсы — шорт «пустых» пампов", "", __doc__.strip(), "",
           f"Пампов: {len(A)} (2021–24: {len(IS)}, 2025–26: {len(OOS)}).", "",
           "## Все пампы (без фильтров) — шорт", "",
           pd.DataFrame([{"период": p, "n": len(g), **{c: round(g[c].mean(), 2) for c in ["шорт 1д %", "шорт 3д %", "шорт 7д %", "с10/т15", "с15/т20"]}}
                         for p, g in (("2021–24", IS), ("2025–26", OOS))]).to_markdown(index=False), ""]
    for col, bins in FEATS.items():
        out += [f"## {col}", "", table(A, col, bins), ""]
    # подбор правила на 2021–24: до двух условий, стоп/тейк — лучший на IS; проверка на 2025–26
    conds = []
    for col, bins in FEATS.items():
        for b in bins[1:-1]:
            conds.append((f"{col} ≤ {b}", A[col] <= b))
            conds.append((f"{col} > {b}", A[col] > b))
    res = []
    for (n1, m1), (n2, m2) in [(c, ("", pd.Series(True, index=A.index))) for c in conds] + \
            [(conds[i], conds[j]) for i in range(len(conds)) for j in range(i + 1, len(conds))]:
        m = m1 & m2
        isx, oos = A[m & (A["год"] <= 2024)], A[m & (A["год"] >= 2025)]
        if len(isx) < 40 or len(oos) < 30:
            continue
        best = max(sims, key=lambda c: isx[c].mean())
        res.append({"правило": n1 + (f" и {n2}" if n2 else ""), "стоп/тейк": best, "2021–24: n": len(isx),
                    "2021–24 %": round(isx[best].mean(), 2), "2025–26: n": len(oos), "2025–26 %": round(oos[best].mean(), 2),
                    "2025–26 в плюсе": f"{(oos[best] > 0).mean() * 100:.0f}%"})
    R = pd.DataFrame(res).sort_values("2021–24 %", ascending=False)
    out += ["## Лучшие правила на 2021–24 и как они прошли 2025–26 (топ-25 по 2021–24)", "",
            R.head(25).to_markdown(index=False), "",
            f"Из правил с плюсом на 2021–24 в плюсе и на 2025–26: {(R[R['2021–24 %'] > 0]['2025–26 %'] > 0).mean() * 100:.0f}%.", ""]
    A.to_csv(f"{OUT}/spot_perp_all.csv.gz", index=False)
    R.to_csv(f"{OUT}/spot_perp_rules.csv.gz", index=False)
    with open(f"{OUT}/spot_perp_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
