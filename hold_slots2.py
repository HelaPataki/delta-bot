import pandas as pd, io, contextlib
s_ = open("total_2026.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index('def go(')].replace("RSV = 0;", "RSV = 0;", 1))
P = pd.read_csv("results/hold/paths.csv.gz"); P = P[P.v == "нов"]
def mk(rules):
    z = P.copy()
    for s, h in rules.items():
        i = (z["стратегия"] == s) & ((z["выход"] - z["вход"]) > h * 3.6e6 + 1.8e6) & z[f"h{h}"].notna() & ~((s == "новости") & (z.r < -39)); z.loc[i, "r"] = z.loc[i, f"h{h}"]; z.loc[i, "выход"] = z.loc[i, "вход"] + h * 3600000
    return z
BB = {}
def go2(nm, rules, n=600):
    z = mk(rules); o = []
    for y in (2025, 2026):
        Z = z[z.y == y][["стратегия", "монета", "вход", "выход", "r"]].reset_index(drop=True); R = [sim(Z, i, .15, .5) for i in range(n)]; e = np.array([r[0] for r in R]); b = BB.setdefault(y, e); o.append(f"{y}: сред {np.median(e):6,.0f} 5% {np.percentile(e,5):6,.0f} худш {e.min():5,.0f} проc {np.median([r[1] for r in R]):.0f}% лучше {(e>b).mean():.0%}")
    print(f"{nm:34s} " + " | ".join(o), flush=True)
go2("сейчас", {})
for h in (96, 144, 168): go2(f"L3 ⚡ {h//24} дн", {"L3f": h})
for h in (96, 144): go2(f"L3 обычный {h//24} дн", {"L3": h})
go2("L3 и ⚡ 5 дн", {"L3": 120, "L3f": 120}); go2("L3 и ⚡ 7 дн", {"L3": 168, "L3f": 168})
for h in (96, 120): go2(f"делистинг {h//24} дн", {"делистинг": h})
# сколько даёт случай: ⚡ 5 дн, но без самой «удачной» обрезанной сделки каждого года
z0 = P.copy(); j = (P["стратегия"] == "L3f") & ((P["выход"] - P["вход"]) > 120.5 * 3.6e6); d = (P.h120 - P.r).where(j); drop = [d[P.y == y].nlargest(2).index.tolist() for y in (2025, 2026)]; P2 = P; P.loc[sum(drop, []), "h120"] = np.nan; go2("⚡ 5 дн, без 2 лучших случаев", {"L3f": 120})
