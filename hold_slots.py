import pandas as pd, io, contextlib
s_ = open("total_2026.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index('def go(')].replace("RSV = 0;", "RSV = 0;", 1))
K["кс"], MAXS["кс"], PR["кс"] = .5, 2, 5.6   # 26.12: «сквиз» — полслота, не больше 2, последним (до этого в CSV-прогонах шёл целым слотом без предела)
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
for h in (48, 72, 96): go2(f"новости {h//24} дн", {"новости": h})
for h in (96, 120): go2(f"разблокировка {h//24} дн", {"разблокировка": h})
for h in (72, 120, 168, 240): go2(f"L3 обычный {h//24} дн", {"L3": h})
for h in (72, 120): go2(f"L3 ⚡ {h//24} дн", {"L3f": h})
for h in (96, 120, 144): go2(f"upbit {h//24} дн", {"upbit": h})
go2("корейский памп 2 дн", {"кп": 48})
