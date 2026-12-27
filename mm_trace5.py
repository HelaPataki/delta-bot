"""Сколько пампов +200% поймали бы «сквиз» и L3 (настоящие списки сделок results/hold/paths) и на каком условии «сквиза» отвалились остальные."""
import io, contextlib, numpy as np, pandas as pd
s_ = open("mm_trace2.py").read(); s_ = s_[:s_.index("R = []\nfor s, g")]
with contextlib.redirect_stdout(io.StringIO()): exec(s_)
P["y"] = pd.to_datetime(P.t, unit="ms").dt.year; M = P[(P.y >= 2025)].copy(); D = 86400000; M["старт"] = M.t + D; M["верх"] = M["старт"] + (M["дней"] + 1) * D
X = pd.read_csv("results/hold/paths.csv.gz"); X = X[X.v == "нов"]; G = {s: g.reset_index(drop=True) for s, g in d.groupby("s")}
print("последний сквиз", pd.to_datetime(X[X["стратегия"] == "кс"]["вход"].max(), unit="ms"), "L3", pd.to_datetime(X[X["стратегия"].isin(["L3", "L3f"])]["вход"].max(), unit="ms"))
def hit(r, st): return X[X["стратегия"].isin(st) & (X["монета"] == r.s) & (X["вход"] >= r["старт"]) & (X["вход"] < r["верх"])]
def why(r):
    g = G[r.s]; t = g.t.to_numpy(); a = int(np.searchsorted(t, r["старт"])); z = a + int(r["дней"]); q, o, h, l, c, ls = (g[x].to_numpy(float) for x in ("q", "o", "h", "l", "c", "ls")); best = 0
    for n in range(a, z):
        for i in range(max(20, n - 10), n):
            b = np.median(q[i - 20:i]); 
            if q[i] < 1e6 or q[i] < 10 * b: continue
            best = max(best, 1); hi, lo = max(o[i], c[i]), min(o[i], c[i])
            if ((c[i + 1:n] > hi) | (c[i + 1:n] < lo)).any() or c[n] <= hi: continue
            best = max(best, 2)
            if q[n] < 3 * b: continue
            best = max(best, 3)
            if min(ls[n], ls[min(n + 1, len(ls) - 1)]) < .55: best = 4
    return best
for cl in ("200%+", "100–200%", "50–100%"):
    for y in (2025, 2026):
        m = M[(M["класс"] == cl) & (M.y == y)]; k = [len(hit(r, ["кс"])) > 0 for _, r in m.iterrows()]; l3 = [len(hit(r, ["L3", "L3f"])) > 0 for _, r in m.iterrows()]; an = [len(hit(r, list(set(X["стратегия"]) - {"листинг", "разблокировка", "делистинг", "новости", "кп", "upbit", "ФРС", "шорт"}))) > 0 for _, r in m.iterrows()]
        print(f"{cl:9}{y} пампов {len(m)} | сквиз {sum(k)} ({np.mean(k):.0%}) | L3 {sum(l3)} ({np.mean(l3):.0%}) | любой лонг {sum(an)} ({np.mean(an):.0%})")
m = M[M["класс"] == "200%+"].copy(); m["стадия"] = [why(r) for _, r in m.iterrows()]; m["кс"] = [len(hit(r, ["кс"])) > 0 for _, r in m.iterrows()]; print("до какой стадии дошли (0 нет дня ×10; 1 есть ×10, нет закрытия над телом; 2 есть, но объём дня <×3; 3 толпа не в шортах; 4 всё):", pd.crosstab(m["стадия"], m["кс"]).to_string())
print("\nпойманные: сделка бота"); 
for _, r in m.sort_values("рост", ascending=False).iterrows():
    h = hit(r, ["кс", "L3", "L3f"]); base = G[r.s]; lo = base[base.t == r["старт"]].l.iat[0]
    if len(h): print(f"{r.s:14} {pd.to_datetime(r['старт'],unit='ms'):%d.%m.%y} +{r['рост']*100:.0f}% за {r['дней']:.0f} дн |", "; ".join(f"{x.стратегия} {pd.to_datetime(x.вход,unit='ms'):%d.%m} {x.r:+.0f}% (от дна уже +{(base[base.t<=x.вход].c.iat[-2 if x.вход%D==0 else -1]/lo-1)*100:.0f}%)" for x in h.itertuples()))
print("\nсвежие 200%+"); mm = m.sort_values("старт", ascending=False).head(16)
for _, r in mm.iterrows(): g = G[r.s]; w = g[(g.t >= r["старт"])].head(int(r["дней"]) + 1); print(r.s, f"{pd.to_datetime(r['старт'],unit='ms'):%d.%m.%y}", f"дно {w.l.iat[0]:g} верх {w.h.max():g} {pd.to_datetime(w.t.iat[-1],unit='ms'):%d.%m}", f"+{r['рост']*100:.0f}% за {r['дней']:.0f} дн, стадия {r['стадия']}, сквиз {r['кс']}, L3 {len(hit(r,['L3','L3f']))}")
z = X[(X["стратегия"] == "кс")]; print("всего сквизов", z.groupby("y").r.agg(["count", "mean"]).round(1).to_string())
