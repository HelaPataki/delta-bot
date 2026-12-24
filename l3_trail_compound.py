"""L3: подвижный стоп вместо тейка, сложный %, $100, ×2, бот как на 24.12 (с корейским пампом). 1000 прогонов, одинаковые номера прогонов у вариантов."""
import io, contextlib, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
s_ = open("l3_why_slots.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index('run("бот сейчас"')])
f = pd.read_csv("results/upbit_more/volume.csv.gz"); f["y"] = pd.to_datetime(f.t, unit="ms").dt.year; a = f[(f["сигнал"] == "сутки ×5, доля ≥50%") & (f["ход24"] >= 15)].dropna(subset=["шорт 72ч"]); PR["кп"] = 5.5; K["кп"] = .5; MAXS["кп"] = 2
KEEP = [c[2:] for c in A if c.startswith("E ")]
for y, x in list(XX.items()):
    k = pd.MultiIndex.from_arrays([x["монета"], x["вход"]])
    for n in KEEP: x["Y" + n] = A["Y " + n].reindex(k).to_numpy(); x["E" + n] = A["E " + n].reindex(k).to_numpy()
    q = a[a.y == y]; XX[y] = pd.concat([x, pd.DataFrame({"стратегия": "кп", "монета": q["монета"], "вход": q.t.astype("int64"), "выход": (q.t + 72 * 3600000).astype("int64"), "r": q["шорт 72ч"], "L": False})]).reset_index(drop=True); XX[y]["L"] = XX[y]["L"].astype(bool)
    z = XX[y][XX[y].L]; print(y, "сделок L3", len(z), "без 5-минуток", z["Yс10 т20 7д"].isna().sum(), "кп", len(q))
TR = "с10 подв20/10 14д"
def two(x, a, b): return ext(ext(x, a, "L3"), b, "L3f")
def cut(x, k):
    x = two(x, TR, TR); j = x[x.L].r.sort_values().index[-k:]; x.loc[j, "r"] = np.minimum(x.loc[j, "r"], 20); return x
V = {"СЕЙЧАС (тейк 20, ⚡ 30)": lambda x: two(x, "с10 т20 7д", "с10 т30 7д"), "ПОДВИЖНЫЙ у всех L3": lambda x: two(x, TR, TR), "подвижный только у обычных": lambda x: two(x, TR, "с10 т30 7д"), "подвижный только у ⚡": lambda x: two(x, "с10 т20 7д", TR), "подвижный 20/15, 14 дней": lambda x: two(x, "с10 подв20/15 14д", "с10 подв20/15 14д"), "подвижный 15/10, 7 дней": lambda x: two(x, "с10 подв15/10 7д", "с10 подв15/10 7д"), "подвижный, 5 лучших срезаны до +20%": lambda x: cut(x, 5)}
P_ = {}
for sl in (.5, 1.):
    for nm, g in V.items():
        if sl == 1. and nm not in list(V)[:2]: continue
        o = []
        for y in (2025, 2026):
            Z = g(XX[y].copy())[["стратегия", "монета", "вход", "выход", "r"]].reset_index(drop=True); R = [sim(Z, i, .15, sl) for i in range(1000)]; e = np.array([r[:2] for r in R]); P_[nm, y, sl] = R; b = np.array([r[0] for r in P_[list(V)[0], y, sl]]); o.append(f"{y}: средний {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} худш {e[:,0].min():5,.0f} просадка {np.median(e[:,1]):.0f}/{e[:,1].max():.0f}% лучше базы {(e[:,0]>b).mean():.0%} ×{np.median(e[:,0]/b):.2f}")
        print(f"−{sl}% {nm:38s} " + " | ".join(o), flush=True)
def mon(R, y):
    M = pd.DataFrame([pd.Series({pd.to_datetime(t, unit="ms").month if pd.to_datetime(t, unit="ms").year == y else 12: q for t, q, *_ in r[3]}) for r in R]).reindex(columns=range(1, 13)).ffill(axis=1).fillna(100); return M.median().round(0).astype(int).tolist()
for y in (2025, 2026):
    for nm in list(V)[:2]: R = P_[nm, y, .5]; w = np.argmin([r[0] for r in R]); print(y, nm, "медиана по месяцам", mon(R, y), "худший", mon([R[w]], y)); c = pd.concat([pd.DataFrame(r[3], columns=["t", "eq", "g", "s"]).assign(L=lambda d: d.s.isin(["L3", "L3f"])) for r in R[:300]]); n = c.L.sum() / 300; print("   сделок L3 за год", round(n), "доля прибыли L3", f"{c[c.L].g.sum()/c.g.sum():.0%}", "всего сделок", round(len(c) / 300))
