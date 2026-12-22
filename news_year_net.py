"""Новостной шорт (стоп 40%, 5 дней) за NEWS_YEAR: итог с фандингом, если просто держать, и выход через 24/48/72 ч."""
import numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
import news_hist as N, levtier as LT
from spot_listing2 import funding
D, H = 86400_000, 3600_000
n = pd.read_csv(f"{N.OUT}/news_short_trades.csv").to_dict("records")
def one(r):
    e = int(r["вход"]); end = e + 5 * D
    k = LT.hours(r["монета"], pd.Timestamp(e, unit="ms"), pd.Timestamp(end, unit="ms"))
    if k is None: return None
    k = k[(k.t >= e) & (k.t < end)].reset_index(drop=True)
    if not len(k): return None
    f = funding(r["монета"], e, end); o = {"монета": r["монета"], "вход": e, "r": r["r"], "экстрим": False}
    if f is not None: o["экстрим"] = bool((f[(f.t > e) & (f.t < end)].r * 100 <= -0.3).any())
    en = k.o[0]
    for h in (24, 48, 72, 120):
        w = k[k.t < e + h * H]; s = np.nonzero(w.h.to_numpy() >= en * 1.4)[0]
        res, tx = (-40, w.t.iloc[s[0]] + H) if len(s) else ((1 - w.c.iloc[-1] / en) * 100, e + h * H)
        o[f"{h}ч"] = res - 0.1 + (f[(f.t > e + 60_000) & (f.t <= tx)].r.sum() * 100 if f is not None else 0)
    return o
with ThreadPoolExecutor(8) as ex: R = pd.DataFrame([x for x in ex.map(one, n) if x])
R.to_csv(f"{N.OUT}/net.csv", index=False); R["мес"] = pd.to_datetime(R["вход"], unit="ms").dt.strftime("%Y-%m")
c = ["24ч", "48ч", "72ч", "120ч"]; L = [__doc__, f"сделок {len(R)}", R[c].agg(["mean", "median"]).round(2).to_markdown(), "", f"в плюсе {(R['120ч'] > 0).mean() * 100:.0f}%, стопов {(R['120ч'] < -38).mean() * 100:.0f}%", "",
     R.groupby("экстрим")[c].agg("mean").round(2).assign(n=R.groupby("экстрим").size()).to_markdown(), "", R.groupby("мес")["120ч"].agg(["size", "mean"]).round(1).to_markdown()]
eq = pk = 100.; dd = 0.
for _, x in R.groupby("вход"): eq *= 1 + x["120ч"].sum() / 800; pk = max(pk, eq); dd = max(dd, 1 - eq / pk)
L.append(f"\n$100 → ${eq:.0f}, просадка {dd * 100:.0f}% (1/16 депозита ×2, только эта стратегия)")
open(f"{N.OUT}/net.md", "w").write("\n".join(L)); print("\n".join(L))
