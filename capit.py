"""5) Лонг «шортисты сдаются» (21.12.2026): зеркало шорта «фандинг + OI».

Проверка на закрытии 4h-свечи (как у шорта): средний фандинг за 24 ч ≤ −0,2% (на 8 ч) — шорты перегреты, НО открытый
интерес за 24 ч упал на X% и больше (шортисты закрываются) → лонг по рынку через 2 мин. Пороги OI: −10 / −20 / −30%.
Цена за 24 ч — любая (отдельно смотрим, упала она или выросла). Капа $10–400M, оборот ≥ $50k, первый сигнал подряд.
Выход: стоп −4,3% / тейк +7,74% / 24 ч (как у шорта, зеркально) и просто ход цены через 24 / 72 ч. Комиссия 0,1%,
фандинг учтён (лонг получает минусовой). 2025-01 – 2026-11, архив Binance. MODE=prep → shard → combine.
"""
import glob
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import delta_tf as DT
import pump_life as PL
import short_tf as S
import vp_break as VB

OUT = "results/capit"
S.OUT = DT.OUT = OUT
H, MIN = 3_600_000, 60_000
OIS = (-10.0, -20.0, -30.0)


def trade_long(sym, T, ft, fr):
    m = DT.mins(sym, T + S.DELAY, T + S.DELAY + 72 * H + MIN)
    if m is None or len(m) < 10:
        return None
    t, o, h, l, cl = (m[x].to_numpy() for x in ("t", "o", "h", "l", "c"))
    e = o[0]
    n24 = min(len(cl) - 1, 24 * 60)
    sl, tp = e * (1 - S.STOP / 100), e * (1 + S.TAKE / 100)
    hs, ht = np.nonzero(l[:n24 + 1] <= sl)[0], np.nonzero(h[:n24 + 1] >= tp)[0]
    a_, b_ = (hs[0] if len(hs) else 10**9), (ht[0] if len(ht) else 10**9)
    if a_ <= b_ and a_ < 10**9:
        r, k = -S.STOP, a_
    elif b_ < 10**9:
        r, k = S.TAKE, b_
    else:
        r, k = (cl[n24] / e - 1) * 100, n24
    t_in, t_out = int(t[0]), int(t[k] + MIN)
    fund = -fr[(ft > t_in) & (ft <= t_out)].sum() * 100
    return {"вход": t_in, "итог %": r + fund - S.FEE, "цена 24ч %": (cl[n24] / e - 1) * 100,
            "цена 72ч %": (cl[-1] / e - 1) * 100}


def coin(sym, cap):
    k = VB.monthly(sym, "15m", PL_months())
    F = S.funding(sym)
    if k is None or F is None or len(k) < 500:
        return []
    T = k.open_time.to_numpy().astype("int64") + 15 * MIN
    c, qv = k.close.to_numpy(), k.quote_volume.to_numpy()
    ft, f8, fr = F.t.to_numpy(), F.rate8.to_numpy(), F.rate.to_numpy()
    cs = np.concatenate([[0], np.cumsum(f8)])
    i1, i0 = np.searchsorted(ft, T, side="right"), np.searchsorted(ft, T - 24 * H, side="right")
    cnt = i1 - i0
    fund24 = np.where(cnt > 0, (cs[i1] - cs[i0]) / np.maximum(cnt, 1), np.nan) * 100
    j24 = np.searchsorted(T, T - 24 * H)
    ok24 = (j24 < len(T)) & (T[np.clip(j24, 0, len(T) - 1)] == T - 24 * H)
    px24 = np.where(ok24, (c / c[np.clip(j24, 0, len(T) - 1)] - 1) * 100, np.nan)
    turn24 = pd.Series(qv).rolling(96).sum().to_numpy()
    mcap = cap * c / c[-1]
    on4 = (T % (4 * H) == 0)
    pre = on4 & (fund24 <= S.FUND) & (turn24 >= 50_000) & (mcap >= 10e6) & (mcap <= 400e6) & \
        (T >= pd.Timestamp(DT.D0).value // 10**6)
    if not pre.any():
        return []
    import datetime as dt
    days = set()
    for t in T[pre]:
        d = dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).date()
        days |= {d, d - dt.timedelta(days=1), d - dt.timedelta(days=2)}
    met = PL.metrics(sym, days)
    if met is None or met.empty:
        return []
    ot, ov = met.t.to_numpy(), met.oi.to_numpy()

    def asof(q):
        idx = np.searchsorted(ot, q, side="right") - 1
        val = np.where(idx >= 0, ov[np.clip(idx, 0, None)], np.nan)
        age = q - np.where(idx >= 0, ot[np.clip(idx, 0, None)], -1e18)
        return np.where(age <= 30 * MIN, val, np.nan)
    oi = np.full(len(T), np.nan)
    oi[pre] = (asof(T[pre]) / asof(T[pre] - 24 * H) - 1) * 100
    rows = []
    for th in OIS:
        cond = pre & (oi <= th)
        idx = np.nonzero(on4)[0]
        prev, busy = False, 0
        for i in idx:
            now = bool(cond[i]); first = now and not prev; prev = now
            if not first or T[i] < busy:
                continue
            res = trade_long(sym, int(T[i]), ft, fr)
            if res is None:
                continue
            busy = res["вход"] + 24 * H
            rows.append({"порог OI": th, "symbol": sym, "T": int(T[i]), "год": pd.Timestamp(int(T[i]), unit="ms").year,
                         "фандинг24": round(fund24[i], 3), "OI24 %": round(oi[i], 1), "цена24 %": round(px24[i], 1), **res})
    return rows


def PL_months():
    import history as Hst
    return Hst.months(DT.D0.replace(day=1) - __import__("datetime").timedelta(days=31), DT.D1)


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    uni = json.load(open(f"{OUT}/universe.json"))
    mine = sorted(uni)[k_::n_]
    R = []

    def work(s):
        try:
            return coin(s, uni[s])
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True); return []
    with ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(work, mine)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(mine)}: {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["период"] = np.where(A["T"] < pd.Timestamp("2026-01-01").value // 10**6, "2025", "2026")
    A["цена до"] = np.where(A["цена24 %"] < -2, "цена падала (< −2%)", "цена не падала")
    L = ["# 5) Лонг «шортисты сдаются»", "", __doc__.strip(), ""]
    for keys in (["порог OI", "период"], ["порог OI", "цена до", "период"]):
        g = A.groupby(keys)
        t = pd.DataFrame({"сделок": g.size(), "итог % (стоп/тейк/24ч)": g["итог %"].mean().round(2),
                          "в плюсе %": g["итог %"].apply(lambda x: (x > 0).mean() * 100).round(0),
                          "цена 24ч %": g["цена 24ч %"].mean().round(2), "цена 72ч %": g["цена 72ч %"].mean().round(2)})
        L += [t.to_markdown(), ""]
    A.to_csv(f"{OUT}/capit_all.csv.gz", index=False)
    open(f"{OUT}/capit_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    {"prep": DT.prep, "combine": combine}.get(os.environ.get("MODE"), shard)()
