import os, sys, tempfile, time
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); sys.path[:0] = ["server", "."]
import pandas as pd
from common import get, kyiv
A = pd.read_csv("results/candle15_brk/y2026.csv.gz"); A = A[A["л мин"].notna() & (A["л с10 т20 3д"] < -10) & (A["тело"] > 4) & (A.q > 1e6)].sort_values("t", ascending=False).drop_duplicates("s"); import json, re; TF = set(re.findall(r"[A-Z0-9]+USDT", open("tradfi_auto.json").read())) | {"ASTSUSDT", "MINIMAXUSDT"}; A = A[~A.s.isin(TF)].head(12)
B = pd.read_csv("results/candle15_brk/y2026.csv.gz"); B = B[B.t >= A.t.min()]; B = B[(B["тело"] > 4) & (B.q > 1e6)]; print("OK всего", len(B), "не сработал ордер", B["л мин"].isna().sum(), "сработал", B["л мин"].notna().sum(), "стоп", (B["л с10 т20 3д"] < -10).sum(), "тейк", (B["л с10 т20 3д"] > 15).sum(), kyiv(int(A.t.min())), kyiv(int(B.t.max())))
for x in A.itertuples():
    t = int(x.t); k = get("/fapi/v1/klines", {"symbol": x.s, "interval": "15m", "startTime": t, "limit": 400}); h = float(k[0][2]); te = int(x._asdict().get("л_t", 0) or A.loc[x.Index, "л t"]); e = None
    for z in k[1:]:
        o, hi, lo = map(float, z[1:4])
        if e is None:
            if hi > h: e = max(h * 1.0001, o); ti = z[0]; mx = e
            else: continue
        if lo <= e * .9: print("OK", x.s, "свеча", kyiv(t), f"×{x.x:.0f} тело {x.тело:+.1f}% верх {h:g} вход", kyiv(ti), f"{e:g} макс после входа {(mx/e-1)*100:+.1f}% стоп", kyiv(z[0]), f"{e*.9:g}"); break
        mx = max(mx, hi)
    time.sleep(1)
