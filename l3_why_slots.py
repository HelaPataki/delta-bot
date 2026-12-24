"""L3 в слотах: фильтр «спот молчит» против случайного отсева такой же доли; выходы."""
import io, contextlib, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()): exec(open("combo_final_sim.py").read().split("cut = X[")[0])
A = pd.read_csv("results/l3_why/all.csv.gz"); A = A[A["вид"].notna()].drop_duplicates(["монета", "t"]).set_index(["монета", "t"]); XX = {y: pd.read_csv(f"results/combo_final{y}_trades.csv") for y in (2025, 2026)}; Q = {}
for y, x in XX.items():
    x["L"] = x["стратегия"].isin(["L3", "L3f"]); k = pd.MultiIndex.from_arrays([x["монета"], x["вход"]]); x["sp"] = A["спот доля 15м"].reindex(k).to_numpy(); x["sp1"] = A["спот доля 1ч"].reindex(k).to_numpy()
    for n in ("с10 тнет 7д", "с10 подв20/10 14д", "с10 т40 7д", "с10 т30 7д"): x["Y" + n] = A["Y " + n].reindex(k).to_numpy(); x["E" + n] = A["E " + n].reindex(k).to_numpy()
    z = x[x.L]; g = z[~(z.sp >= .2)]; print(y, "L3", len(z), "покрыто", k.isin(A.index)[x.L].mean().round(2), "спот ≥0,2:", (z.sp >= .2).sum(), "их средняя", z[z.sp >= .2].r.mean().round(2), "остальные", g.r.mean().round(2), "| по видам", {v: (len(q), round(q[q.sp >= .2].r.mean(), 1), round(q[~(q.sp >= .2)].r.mean(), 1)) for v, q in z.groupby("стратегия")})
def run(nm, f, n=300):
    o = []
    for y in XX: e = np.array([sim(f(XX[y].copy(), i)[["стратегия", "монета", "вход", "выход", "r"]].reset_index(drop=True), i, .15)[:2] for i in range(n)]); o.append(f"{y}: {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} худ {e[:,0].min():5,.0f} пр {np.median(e[:,1]):.0f}%")
    print(f"{nm:44s} " + " | ".join(o), flush=True)
def rnd(x, i, th): m = x.L & (x.sp >= th); j = np.random.default_rng(1000 + i).choice(np.flatnonzero(x.L), m.sum(), replace=False); return x.drop(x.index[j])
def ext(x, n, only=None): m = x.L & x["Y" + n].notna() & (True if only is None else x["стратегия"] == only); x.loc[m, "r"] = x.loc[m, "Y" + n] + .2; x.loc[m, "выход"] = x.loc[m, "E" + n].astype("int64"); return x
run("бот сейчас", lambda x, i: x)
for th in (.1, .15, .2, .25, .3): run(f"L3 только при спот-доле < {th}", lambda x, i: x[~(x.L & (x.sp >= th))]); run(f"   случайный отсев той же доли", lambda x, i: rnd(x, i, th))
run("L3 при спот-доле 1ч < 0.2", lambda x, i: x[~(x.L & (x.sp1 >= .2))]); run("совсем без L3", lambda x, i: x[~x.L]); run("без обычного L3", lambda x, i: x[x["стратегия"] != "L3"])
for n in ("с10 тнет 7д", "с10 подв20/10 14д", "с10 т40 7д"): run(f"обычный L3: {n}", lambda x, i: ext(x, n, "L3")); run(f"весь L3: {n}", lambda x, i: ext(x, n))
