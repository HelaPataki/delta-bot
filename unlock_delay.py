"""Разблокировка: вход не в 02:00, а на N минут позже (1m, стоп 15, тейк 10, выход в тот же срок, без фандинга)."""
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import big_day as G
T = pd.read_csv("results/hold/trades.csv"); T = T[(T["стратегия"] == "разблокировка") & (T.v == "нов")]; DL = (0, 1, 2, 3, 5, 7, 10, 15, 30, 60, 120)
def one(a):
    s, g = a
    try:
        s2 = s if s.endswith("USDT") else s + "USDT"; ms = [m for m in sorted({(pd.to_datetime(t, unit="ms") + pd.Timedelta(days=q)).date().replace(day=1) for t in g["вход"] for q in (0, 7)}) if m <= G.LAST]; k = G.kl(s2, "1m", ms)
        if k is None: return []
        t, o, h, l = (k[c].to_numpy() for c in "tohl"); R = []
        for w, x, r, y in zip(g["вход"], g["выход"], g.r, g.y):
            z = {"монета": s, "вход": w, "r": r, "y": y, "выход": x}; end = w + 6 * 86400000; je = int(np.searchsorted(t, end))
            for d in DL:
                j = int(np.searchsorted(t, w + d * 60000))
                if je >= len(t) or j >= len(t) or t[j] - w > (d + 5) * 60000: break
                e = o[j]; hs = np.flatnonzero(h[j:je] >= e * 1.15); ht = np.flatnonzero(l[j:je] <= e * .9); a_, b_ = (hs[0] if len(hs) else 10**9), (ht[0] if len(ht) else 10**9)
                z[f"d{d}"] = -15. if a_ <= b_ and a_ < 10**9 else 10. if b_ < 10**9 else (1 - o[je] / e) * 100; z[f"e{d}"] = (e / o[int(np.searchsorted(t, w))] - 1) * 100
            R.append(z)
        return R
    except Exception as ex: print(s, repr(ex), flush=True); return []  # noqa: BLE001
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: R = pd.DataFrame([z for y in ex.map(one, list(T.groupby("монета"))) for z in y])
    R.to_csv("results/hold/unlock_delay.csv", index=False, float_format="%.4f"); q = R.dropna(subset=["d120"]); print("сделок", len(T), "посчитано", len(q), "сверка с r:", (q.d0 - q.r).describe().round(2).to_dict())
    for d in DL: print(f"+{d:3d} мин: цена входа выше на {q[f'e{d}'].mean():+.3f}% (медиана {q[f'e{d}'].median():+.3f}) | итог {q[f'd{d}'].mean():+.2f}% (2025 {q[f'd{d}'][q.y==2025].mean():+.2f}, 2026 {q[f'd{d}'][q.y==2026].mean():+.2f}) | разница {(q[f'd{d}']-q.d0).mean():+.2f}±{(q[f'd{d}']-q.d0).std()/len(q)**.5:.2f}, лучше у {(q[f'd{d}']>q.d0).mean():.0%} | стопов {(q[f'd{d}']==-15).mean():.0%}")
