"""Резерв слота под листинги/разблокировки в ближайшие N ч: как влияет на итог ($100, −0,5%, 15% пропусков, потолок $1000)."""
import pandas as pd, numpy as np, io, contextlib, sys
from bisect import bisect_right
s_ = open("hold_slots.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index('BB = {}')])
Z0 = mk({"L3f": 120}); CALS = {"листинг", "разблокировка"}
q = src.replace("eq - sum(o[2] for o in op) - 10.3)", "eq - sum(o[2] for o in op) - 10.3, 500)"); assert q != src
q2 = q.replace("k = K.get(s, 1.); u = sum(o[5] for o in op)", "k = K.get(s, 1.); u = sum(o[5] for o in op) + (0 if s in CALS or not HRS else bisect_right(CT, v.вход + HRS * 3600000) - bisect_right(CT, v.вход))"); assert q2 != q; exec(q2)
y = int(sys.argv[1]); Z = Z0[Z0.y == y][["стратегия", "монета", "вход", "выход", "r"]].reset_index(drop=True); CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); b = None
for HRS in (0, 1, 4, 12, 24):
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(1000)]; e = np.array([r[0] for r in R]); 
        if HRS == 0: b = {**(b or {}), sl: e}
        n = np.mean([len(r[3]) for r in R]); c = np.mean([sum(p[3] in CALS for p in r[3]) for r in R]); print(f"{y} резерв {HRS:2d} ч −{sl}%: средний ${np.median(e):7,.0f} 5% ${np.percentile(e,5):6,.0f} худший ${e.min():6,.0f} просадка {np.median([r[1] for r in R]):.0f}% | сделок {n:.0f}, календарных {c:.0f} из {len(CT)*.85:.0f} | лучше чем без резерва {(e>b[sl]).mean():.0%}", flush=True)
