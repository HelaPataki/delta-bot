"""Сколько держать: по каждой сделке итоговой симуляции — её результат, если закрыть на k-й день (1h, фандинг, те же издержки)."""
import datetime as dt
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import big_day as G
Hst, PL, B, D = G.Hst, G.PL, G.B, G.D
T = pd.read_csv("results/hold/trades.csv"); T["i"] = range(len(T)); LONG = {"L3", "L3f", "лонг", "кс"}
def one(a):
    s, g = a
    try:
        s2 = s if s.endswith("USDT") else s + "USDT"; ms = sorted({(pd.to_datetime(t, unit="ms") + pd.Timedelta(days=q)).date().replace(day=1) for t in g["вход"] for q in (0, 8, 15)}); ms = [m for m in ms if m <= G.LAST]; k = G.kl(s2, "1h", ms)
        if k is None: return []
        t, o, c = k.t.to_numpy(), k.o.to_numpy(), k.c.to_numpy(); F = [PL.zip_csv(f"{B}/monthly/fundingRate/{s2}/{s2}-fundingRate-{m:%Y-%m}.zip") for m in ms if m <= dt.date(2026, 11, 1)]; F = [f for f in F if f is not None]; ft, fr = np.array([0.]), np.array([0., 0.])
        if F: f = pd.concat(F); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1).sort_values("t"); ft = f.t.to_numpy(); fr = np.r_[0, f.r.cumsum().to_numpy()] * 100
        fc = lambda x: fr[np.searchsorted(ft, x + 60000, side="right")]; R = []
        for r in g.itertuples(index=False):
            w, x, st = r[g.columns.get_loc("вход")], r[g.columns.get_loc("выход")], r[g.columns.get_loc("стратегия")]; sd = 1 if st in LONG else -1; j = int(np.searchsorted(t, w)); 
            if j >= len(t) or t[j] - w > 3.6e6: continue
            e = o[j]; z = {"i": r[g.columns.get_loc("i")]}
            for h in (12, 24, 36, 48, 60, 72, 84, 96, 108, 120, 132, 144, 168, 192, 216, 240, 264, 288, 312, 336):
                q = w + h * 3600000
                if q >= x - 1800000: break
                m = int(np.searchsorted(t, q))
                if m >= len(t): break
                z[f"h{h}"] = sd * (o[m] / e - 1) * 100 - sd * (fc(q) - fc(w)) - .1
            m = min(int(np.searchsorted(t, x)), len(t) - 1); z["mtm"] = sd * (o[m] / e - 1) * 100 - sd * (fc(x) - fc(w)) - .1; R.append(z)
        return R
    except Exception as e: print(s, repr(e), flush=True); return []  # noqa: BLE001
if __name__ == "__main__":
    with ProcessPoolExecutor(8) as ex: R = [z for y in ex.map(one, list(T.groupby("монета"))) for z in y]
    x = T.merge(pd.DataFrame(R), on="i", how="left"); x.to_csv("results/hold/paths.csv.gz", index=False, float_format="%.4f"); print(len(x), x.mtm.notna().mean(), (x.mtm - x.r).groupby(x["стратегия"]).describe().round(2).to_string())
