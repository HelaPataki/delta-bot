s_ = open("l3_why_slots.py").read(); exec(s_[:s_.index('run("бот сейчас"')])
A0 = pd.read_csv("results/l3_why/all.csv.gz"); A0["год"] = pd.to_datetime(A0.t, unit="ms").dt.year; G = A0[A0["фильтр"]]; C_ = A0[A0["вид"].notna()]; Yt = [c for c in A0 if c.startswith("Y ") and ("подв" in c or c in ("Y с10 т20 7д", "Y с10 т30 7д", "Y с10 т40 7д"))]
def f(z, c): v = z[c]; return f"{v.mean():+.2f}±{v.std()/len(v)**.5:.2f} без1% {v.sort_values()[:-max(1,len(v)//100)].mean():+.2f} без5% {v.sort_values()[:-max(1,len(v)//20)].mean():+.2f} " + " ".join(f"{k%100}:{g[c].mean():+.1f}" for k, g in z.groupby("год"))
print("все сигналы с фильтром", len(G)); T = sorted(Yt, key=lambda c: -G[c].mean()); [print(f"  {c[2:]:20s} {f(G, c)} | сделки связки {C_[c].mean():+.2f}") for c in T]
KEEP = [c[2:] for c in A0 if c.startswith("E ")]
for y, x in XX.items():
    k = pd.MultiIndex.from_arrays([x["монета"], x["вход"]])
    for n in KEEP: x["Y" + n] = A["Y " + n].reindex(k).to_numpy(); x["E" + n] = A["E " + n].reindex(k).to_numpy()
    print(y, "по видам (подв20/10 14д против т20/т30)", {v: [round(q["Y" + n].mean(), 2) for n in ("с10 подв20/10 14д", "с10 т20 7д", "с10 т30 7д")] for v, q in x[x.L].groupby("стратегия")})
def two(x, a, b): return ext(ext(x, a, "L3"), b, "L3f")
run("ЧЕСТНАЯ БАЗА: т20 / ⚡ т30, 5-минутки", lambda x, i: two(x, "с10 т20 7д", "с10 т30 7д"))
for n in KEEP:
    if "подв" in n or n in ("с10 т30 7д", "с10 т40 7д", "с10 т20 7д"): run(f"весь L3: {n}", lambda x, i: ext(x, n))
run("только ⚡: подв20/10 14д", lambda x, i: two(x, "с10 т20 7д", "с10 подв20/10 14д")); run("только обычный: подв20/10 14д", lambda x, i: two(x, "с10 подв20/10 14д", "с10 т30 7д"))
def cut(x, n, k): x = ext(x, n); j = x[x.L].r.sort_values().index[-k:]; x.loc[j, "r"] = np.minimum(x.loc[j, "r"], 30); return x
run("весь подв20/10 14д, 3 лучшие срезаны до 30%", lambda x, i: cut(x, "с10 подв20/10 14д", 3))
