"""Сверка server/candle15_paper.py с историей candle15: последние 25 дней, решения и итоги. Ничего не пишет."""
import glob, os, sys, tempfile, time
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); sys.path[:0] = ["server", "."]
import numpy as np, pandas as pd
import candle15_paper as C
A = pd.read_csv("results/candle15/y2026.csv.gz"); now = time.time(); A = A[(A.kind == "с") & (A.t / 1000 > now - 25 * 86400) & (A.t / 1000 < now - 3.3 * 86400)]; A["sig"] = (A["тело"] > 0) & (A["0 толпаΔ"] <= -20)
S = pd.concat([A[A.sig], A[~A.sig].sample(min(60, (~A.sig).sum()), random_state=1)]); ok = bad = 0; T = []
for x in S.itertuples():
    r = C.judge(x.s, int(x.t) // 1000); live = bool(r) and r["событие"] == "вход"
    if live == x.sig: ok += 1
    else: bad += 1; print("РАСХОД", x.s, C.kyiv(x.t), "история", x.sig, r and {k: r[k] for k in r if "L/S" in k or "объём" in k}, "толпаΔ ист", A.loc[x.Index, "0 толпаΔ"])
    if live:
        t = int(x.t) // 1000 + 900; k = C.get("/fapi/v1/klines", {"symbol": x.s, "interval": "15m", "startTime": t * 1000, "limit": 1}); e = float(k[0][1]); q = C.result({"s": x.s, "t": t, "e": e, "o": e}); T.append((q["1"][0], A.loc[x.Index, "0 ш с15 т0 1д"])); print("ИТОГ", x.s, C.kyiv(x.t), "робот", q, "история (−0,3, без фандинга дек.)", round(T[-1][1], 2))
    time.sleep(.2)
print("РЕШЕНИЯ совпало", ok, "разошлось", bad, "| сигналов", int(S.sig.sum()), "среднее робот/история", np.mean(T, axis=0) if T else "")
print("один цикл: цен", len(C.prices()), "монет", len(C.universe())); z = time.time(); C.judge("MAGMAUSDT", 1798339500); print("судья за", round(time.time() - z, 2), "с", C.judge("MAGMAUSDT", 1798339500))
