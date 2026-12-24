import io, contextlib, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
x = pd.read_csv("results/hold/paths.csv.gz"); x["дн"] = (x["выход"] - x["вход"]) / 864e5; HS = [int(c[1:]) for c in x if c[0] == "h" and c[1:].isdigit()]; e = x.mtm - x.r; print("цена не сошлась, |mtm−r| медиана", e.abs().groupby(x["стратегия"]).median().round(2).to_dict())
def cut(z, h): v = z[f"h{h}"]; return z.r.where(z["дн"] * 24 <= h + .5, v)
M = {"новости": 5, "разблокировка": 6, "L3 стар": 7, "L3f стар": 7, "L3 нов": 14, "L3f нов": 14, "upbit": 7, "кс": 14, "листинг": 14, "лонг": 10, "кп": 3, "делистинг": 7}
for n, mx in M.items():
    s, _, v = n.partition(" "); z = x[(x["стратегия"] == s) & (x.v == (v or "нов"))]; tm = z["дн"] > mx - .3; print(f"\n=== {n}: {len(z)} сделок, срок {mx} дн; дошли до срока {tm.mean():.0%}, их средний итог {z.r[tm].mean():+.1f}, в плюсе {(z.r[tm]>0).mean():.0%}; закрылись по стопу/тейку раньше: средний {z.r[~tm].mean():+.1f}")
    print("  день закрытия:", {d: int(((z["дн"] > d - 1) & (z["дн"] <= d) & ~tm).sum()) for d in range(1, mx + 1)})
    for h in HS:
        if h >= mx * 24 or h % 24: continue
        op = z[z["дн"] * 24 > h + .5]; op = op[op[f"h{h}"].notna()]; g = op.r - op[f"h{h}"]
        if len(op) < 8: continue
        nx = op[op["дн"] <= h / 24 + 2]; print(f"  день {h//24}: ещё открыто {len(op)/len(z):4.0%} | удержание дальше {g.mean():+5.1f}±{g.std()/len(g)**.5:.1f} (2025 {g[op.y==2025].mean():+.1f}, 2026 {g[op.y==2026].mean():+.1f}; лучше стало у {(g>0).mean():.0%}) | если всем закрыть в этот день: {cut(z,h).mean():+.2f} против {z.r.mean():+.2f}")
