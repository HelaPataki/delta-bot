"""Собрать все сделки (бой + бумага + запасные выходы) в один файл для полного перебора."""
import io, contextlib, glob, pickle, sys, warnings, numpy as np, pandas as pd; warnings.filterwarnings("ignore")
D = 86400000; P = pd.read_csv("results/hold/paths.csv.gz"); P = P[P.v == "нов"].copy(); sys.argv = ["x", "2026"]; s_ = open("reserve_check.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("y = int(sys")])
T = Z0[["стратегия", "монета", "вход", "выход", "r"]].copy(); T = T.rename(columns=dict(zip(T, ("st", "s", "a", "b", "r")))); O = [T]
W = pd.read_csv("results/hold/wide_trail.csv.gz"); W = W[W["стратегия"] == "кс"].dropna(subset=["пик30"]); O.append(pd.DataFrame({"st": "кс50", "s": W["монета"], "a": W["вход"], "b": W["вход"] + (W["ч вкл50 откат10 14д"] * 3600000).astype("int64"), "r": W["вкл50 откат10 14д"]}))
for nm, y in (("combo_final2025", 2025), ("combo_final2026", 2026)): q = pd.read_csv(f"results/{nm}_trades.csv"); q = q[q["стратегия"] == "шорт"]; O.append(q.rename(columns={"стратегия": "st", "монета": "s", "вход": "a", "выход": "b"})[["st", "s", "a", "b", "r"]])
for y in (2025, 2026):
    for (n, e), q in pickle.load(open(f"/tmp/pp{y}.pkl", "rb")).items():
        if n == "рывок": O.append(pd.DataFrame({"st": "набор50" if e[0] == 50 else "набор20", "s": q.s, "a": q.t + D, "b": q[f"j{e}"] + D, "r": q[f"r{e}"]}))
b = pd.read_csv("results/big_day_close/all.csv.gz"); b = b[(b["напр"] == 1) & (b.x >= 10) & (b["об"] < 3) & (b["ждали"] <= 8) & (b["рек20"] > 1) & b["дн с20 т50 14д"].notna()]; O.append(pd.DataFrame({"st": "возврат", "s": b.s, "a": b.t, "b": b.t + (b["дн с20 т50 14д"] * D).astype("int64"), "r": b["с20 т50 14д"]}))
e = pd.read_csv("results/upbit_open/events.csv.gz"); e = e[e["сигнал"] == "открытие ×100 p3 v1"]; O.append(pd.DataFrame({"st": "к-открытие", "s": e["монета"], "a": e.t, "b": e.t + 3 * D, "r": e["Ш +0ч 3д"]}))
c = pd.concat([pd.read_csv(f, usecols=["s", "t", "kind", "тело", "0 толпаΔ", "0 ш с15 т0 1д"]) for f in sorted(glob.glob("results/candle15/y202[56].csv.gz"))]); c = c[(c.kind == "с") & (c["тело"] > 0) & (c["0 толпаΔ"] <= -20)]; O.append(pd.DataFrame({"st": "свеча15", "s": c.s, "a": c.t + 900000, "b": c.t + 900000 + D, "r": c["0 ш с15 т0 1д"]}))
src = open("smooth_pump2.py").read(); src = src[:src.index("E1, E2 =")]; sys.argv = ["x"]; g_ = {}
with contextlib.redirect_stdout(io.StringIO()): exec(src, g_)
A = g_["A"]; ex = str((50, 20, 30)); q = A[(A["г14"] >= .25) & (A.big < 10) & (A.ls < 1) & (A.y >= 2025)].sort_values(["s", "t"]); ts = {s: z.t.to_numpy() for s, z in pd.read_csv("results/slide26/all.csv.gz", usecols=["s", "t"]).sort_values(["s", "t"]).groupby("s")}; R = []; last = {}
for a in q.index:
    s, t = q.at[a, "s"], q.at[a, "t"]; v, j = q.at[a, ex]
    if t < last.get(s, 0): continue
    x = ts[s][j]; R.append(("плавный", s, t + D, x + D, v)); last[s] = x
O.append(pd.DataFrame(R, columns=["st", "s", "a", "b", "r"])); T = pd.concat(O, ignore_index=True).dropna(); T["s"] = T.s.where(T.s.str.endswith("USDT"), T.s + "USDT"); T[["a", "b"]] = T[["a", "b"]].astype("int64"); y = pd.to_datetime(T.a, unit="ms"); T = T[y.dt.year.between(2025, 2026)]; T["p"] = (y.dt.year - 2025) * 2 + (y.dt.month > 6); T.to_csv("results/review/trades.csv.gz", index=False, float_format="%.4f")
print(T.groupby(["st", "p"]).r.agg(["count", "mean"]).round(1).unstack().to_string())
