"""Шорт «фандинг + OI»: карта ликвидаций на момент сигнала как фильтр (21.12.2026, просьба Анастасии).

Модель — та же, что у L3 (liq_map.py): каждый час прирост OI раскладываем по плечам 5–100x на уровни ликвидации лонгов и
шортов, сгоревшие уровни убираем, не больше реального OI, полураспад 14 дней. Для каждой сделки (950, 2025 – 20.12.2026)
модель прогоняется с T − 45 дней до T (30 дней разгона). Признаки на момент сигнала T:
  шортовые ликвидации над ценой в пределах +3%, +4,3% (наш стоп), +10% — доля от OI и в $ к капитализации;
  лонговые ликвидации под ценой в пределах −3% / −10%; перекос (шорты − лонги) / (шорты + лонги); расстояние до
  крупнейшего шортового кластера над ценой.
Проверка как в short_feat: группы по 2025, фильтр засчитывается, только если помогает и в 2026 янв–сен, и в окт–дек 2026.
MODE=shard → combine (сделки берём из results/short_feat/short_feat_all.csv.gz).
"""
import datetime as dt
import glob
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import liq_map as LM
import pump_life as PL

OUT = "results/short_liq"
H, D = 3_600_000, 86_400_000
SRC = "results/short_feat/short_feat_all.csv.gz"


def coin(sym, rows):
    Ts = sorted(int(r["T"]) for r in rows)
    d0 = (pd.Timestamp(Ts[0] - 46 * D, unit="ms")).date()
    d1 = (pd.Timestamp(Ts[-1], unit="ms")).date()
    k = PL.klines_any("um", sym, d0, d1)
    if k is None or len(k) < 200:
        return []
    days = set()
    for T in Ts:
        d = pd.Timestamp(T - 46 * D, unit="ms").date()
        while d <= pd.Timestamp(T, unit="ms").date():
            days.add(d); d += dt.timedelta(days=1)
    met = PL.metrics(sym, days)
    if met is None or len(met) < 100:
        return []
    OI = PL.AsOf(met, "oi")
    t, h, l, c = (k[x].to_numpy() for x in ("open_time", "high", "low", "close"))
    v, qv = k.volume.to_numpy(), k.quote_volume.to_numpy()
    lo_g = math.log(np.nanmin(l[l > 0]) * 0.3)
    G = int((math.log(np.nanmax(h) * 3) - lo_g) / LM.STEP) + 2
    gi = lambda p: min(G - 1, max(0, int((math.log(p) - lo_g) / LM.STEP)))
    out = []
    cap = {int(r["T"]): r.get("капа $M") for r in rows}
    for T in Ts:
        i_end = int(np.searchsorted(t, T)) - 1                  # последняя закрытая свеча до T
        i0 = int(np.searchsorted(t, T - 45 * D))
        if i_end - i0 < 24 * 20:
            continue
        longs, shorts = np.zeros(G), np.zeros(G)
        prev = np.nan
        oi_last = np.nan
        for i in range(i0, i_end + 1):
            if not (h[i] > 0 and l[i] > 0):
                continue
            longs *= LM.DECAY; shorts *= LM.DECAY
            ih, il = gi(h[i]), gi(l[i])
            shorts[:ih + 1] = 0; longs[il:] = 0
            oi = OI.at(t[i] + H, 2 * H)
            if np.isfinite(oi) and np.isfinite(prev) and oi > prev and v[i] > 0:
                p = qv[i] / v[i]; add = oi - prev
                for L, w in LM.LEV.items():
                    longs[gi(p * (1 - 1 / L + LM.MMR))] += add * w
                    shorts[gi(p * (1 + 1 / L - LM.MMR))] += add * w
            if np.isfinite(oi) and oi > 0:
                for arr in (longs, shorts):
                    s = arr.sum()
                    if s > oi:
                        arr *= oi / s
                prev = oi_last = oi
        if not (np.isfinite(oi_last) and oi_last > 0):
            continue
        px = c[i_end]; ip = gi(px)
        up = lambda k_: shorts[ip + 1:gi(px * (1 + k_)) + 1].sum()
        dn = lambda k_: longs[gi(px * (1 - k_)):ip].sum()
        a3, a43, a10, b3, b10 = up(0.03), up(0.043), up(0.10), dn(0.03), dn(0.10)
        seg = shorts[ip + 1:gi(px * 1.10) + 1]
        big = (math.exp((ip + 1 + int(np.argmax(seg))) * LM.STEP + lo_g) / px - 1) * 100 if seg.sum() > 0 else np.nan
        cp = cap.get(T)
        out.append({"symbol": sym, "T": T,
                    "шорт-ликв +3% / OI": a3 / oi_last, "шорт-ликв до стопа / OI": a43 / oi_last,
                    "шорт-ликв +10% / OI": a10 / oi_last, "лонг-ликв −10% / OI": b10 / oi_last,
                    "перекос 3%": (a3 - b3) / (a3 + b3) if a3 + b3 > 0 else np.nan,
                    "перекос 10%": (a10 - b10) / (a10 + b10) if a10 + b10 > 0 else np.nan,
                    "шорт-ликв +10% $ / капа": a10 * px / (cp * 1e6) if cp and cp > 0 else np.nan,
                    "до крупного кластера %": big})
    return out


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    A = pd.read_csv(SRC)
    syms = sorted(A.symbol.unique())[k_::n_]
    R = []

    def work(s):
        try:
            return coin(s, A[A.symbol == s].to_dict("records"))
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return []
    with ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(work, syms)):
            R += r
            if n % 10 == 0:
                print(f"{n}/{len(syms)}: {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.read_csv(SRC)
    P = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz"))
    A = A.merge(P, on=["symbol", "T"], how="left")
    per = ["2025", "2026 янв–сен", "окт–дек 2026"]
    feats = [c for c in P.columns if c not in ("symbol", "T")]
    L = ["# Шорт «фандинг + OI»: карта ликвидаций как фильтр", "", __doc__.strip(), "",
         f"Сделок: {len(A)}, с картой: {A[feats[0]].notna().sum()}.", ""]
    verdict = []
    for f in feats:
        tr = A[A["период"] == "2025"][f].dropna()
        if tr.nunique() < 3:
            continue
        q1, q2 = tr.quantile([1 / 3, 2 / 3])
        A["_g"] = A[f].map(lambda v: "нет данных" if pd.isna(v) else (f"≤ {q1:.3g}" if v <= q1 else (f"> {q2:.3g}" if v > q2 else f"{q1:.3g}…{q2:.3g}")))
        t = A.pivot_table(index="_g", columns="период", values="итог %", aggfunc=["mean", "size"]).round(2)
        t.columns = [f"{a_} {b_}".replace("mean", "средн").replace("size", "n") for a_, b_ in t.columns]
        L += [f"## {f}", "", t.to_markdown(), ""]
        g25 = A[A["период"] == "2025"].groupby("_g")["итог %"].agg(["mean", "size"])
        g25 = g25[(g25["size"] >= 15) & (g25.index != "нет данных")]
        if len(g25) < 2:
            continue
        worst = g25["mean"].idxmin(); keep = A["_g"] != worst
        res = {"признак": f, "убрать группу": worst}; ok = True
        for p in per:
            a_ = A[A["период"] == p]["итог %"]; k2 = A[(A["период"] == p) & keep]["итог %"]
            res[f"{p}: было"] = round(a_.mean(), 2); res[f"{p}: стало"] = round(k2.mean(), 2); res[f"{p}: осталось"] = f"{len(k2)}/{len(a_)}"
            if p != "2025" and not (k2.mean() > a_.mean() + 0.1):
                ok = False
        res["устойчиво"] = "да" if ok else "нет"; verdict.append(res)
    L[6:6] = ["## Итог", "", pd.DataFrame(verdict).to_markdown(index=False), ""]
    A.drop(columns="_g").to_csv(f"{OUT}/short_liq_all.csv.gz", index=False)
    open(f"{OUT}/short_liq_summary.md", "w").write("\n".join(L))
    print("\n".join(L[:30]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
