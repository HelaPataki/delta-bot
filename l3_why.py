"""Разбор L3: чем прибыльные отличаются от убыточных. 24.12.2026. Все сигналы 2023–26 (капа на момент), признаки на минуту входа (pump_start2.feats), сетка выходов по 5-минуткам.
Вход — открытие 5-минутки в час сигнала. −0,1% комиссия −0,2% проскальзывание, фандинг."""
import os
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import pump_start2 as P, pump_when as W
from spot_listing2 import funding
D, B = 86_400_000, 300_000; OUT = "results/l3_why"
EX = {f"с{s} т{t or 'нет'} {d}д": (s / 100, None, None, t / 100 if t else None, d) for s in (5, 7, 10, 15, 20) for t in (10, 15, 20, 30, 40, 0) for d in (3, 7, 14)}
EX.update({f"с{s} подв{a}/{b} {d}д": (s / 100, a / 100, b / 100, None, d) for s in (7, 10, 15) for a, b in ((10, 7), (10, 10), (15, 10), (20, 10), (20, 15)) for d in (7, 14)})

KEEP = {"с10 т20 7д", "с10 т30 7д", "с10 т40 7д", "с10 тнет 7д", "с10 тнет 3д", "с7 тнет 7д", "с15 тнет 7д", "с10 подв20/10 14д", "с10 подв20/15 14д", "с10 подв20/15 7д", "с10 подв15/10 7д"}


def one(a):
    s, g = a
    try:
        days = sorted({int(t) // D * D for t in g.t}); M = sorted(set(P.months(days)) | {(z.year, z.month) for x in days for z in [pd.Timestamp(x + 15 * D, unit="ms")]}); k = P.kl(s, M, "futures/um")
        if k is None: return []
        sp = P.kl(s, M, "spot"); t = k[:, 0].astype("int64"); f = funding(s, int(t[0]), int(t[-1])); fc = np.zeros(len(t)); fr = None
        if f is not None: f = f.sort_values("t"); fr = f.r.to_numpy() * 100; ft = f.t.to_numpy(); cs = np.r_[0, np.cumsum(fr)]; fc = cs[np.searchsorted(ft, t + B, side="left")]
        R = []
        for x in g.to_dict("records"):
            i = int(np.searchsorted(t, x["t"]))                                    # вход: открытие свечи i
            if i >= len(t) or t[i] != x["t"] or i < 2100 or i + 288 >= len(t): continue
            d0 = int(x["t"] - B) // D * D; a0 = int(np.searchsorted(t, d0)); r = {**x, **P.feats(k, i - 1, k[a0, 1], d0, sp, P.BT["b"], P.metr(s, d0)), "час": (x["t"] // 3600000) % 24, "полный": int(i + 14 * 288 < len(t))}
            if fr is not None: j = np.searchsorted(ft, x["t"] - B); r["фандинг посл"] = fr[j - 1] if j else np.nan; r["фандинг 7д"] = cs[j] - cs[np.searchsorted(ft, x["t"] - 7 * D)]
            for n, e in EX.items(): y, j = W.out(k, i, *e); r["Y " + n] = y - (fc[j] - fc[i]) - .3; r["E " + n] = int(t[j]) if n in KEEP else None
            e = k[i, 1]; z = min(i + 7 * 288, len(t)); hh, ll = k[i:z, 2] / e - 1, k[i:z, 3] / e - 1
            for h in (1, 4, 12, 24, 48): q = min(i + h * 12, len(t) - 1); r[f"Z через {h}ч"] = (k[q, 1] / e - 1) * 100; r[f"Z мин {h}ч"] = ll[:h * 12].min() * 100; r[f"Z макс {h}ч"] = hh[:h * 12].max() * 100
            R.append(r)
        return R
    except Exception as e: print(s, repr(e), flush=True); return []  # noqa: BLE001


if __name__ == "__main__":
    L = pd.read_csv("results/l3_pit/all4y.csv.gz"); L = L[(L["режим"] == "капа по цене") & L["готова"]].drop(columns=["режим", "готова"]); C = pd.concat([pd.read_csv(f"results/combo_final{y}_trades.csv") for y in (2025, 2026)]); C = C[C["стратегия"].isin(["L3", "L3f"])].rename(columns={"вход": "t", "r": "r_combo", "стратегия": "вид"})[["монета", "t", "вид", "r_combo"]]; L = L.merge(C, on=["монета", "t"], how="outer"); L["выход"] = L["выход"].fillna(0); L["фильтр"] = L["фильтр"].fillna(False).astype(bool); P.BT["b"] = P.kl("BTCUSDT", [(y, m) for y in range(2022, 2027) for m in range(1, 13)], "futures/um"); R = []
    with ProcessPoolExecutor(4) as ex:
        for r in ex.map(one, [(s, g) for s, g in L.groupby("монета")]): R += r
    os.makedirs(OUT, exist_ok=True); Q = pd.DataFrame(R); Q = Q.dropna(axis=1, how="all"); I = ["t", "выход"] + [x for x in Q if x.startswith("E ")]; Q[I] = Q[I].astype("int64"); Q.to_csv(f"{OUT}/all.csv.gz", index=False, float_format="%.6g"); print(len(L), len(R))
