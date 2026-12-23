"""Smart Money: проверка по годам лучших сетапов с фильтрами (тренд вниз, оборот верх 30%, BTC ниже MA50)."""
import io, contextlib, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()): exec(open("smc_short_an.py").read())
A["ранг"] = A.groupby(A.t // (30*86400000))["оборот"].rank(pct=True)
def yr(nm, z, x):
    g = z.groupby(["y","w"])[[x, x+"+"]].mean().groupby("y").mean()
    print(f"{nm:62s} {x} n={len(z):6d} " + " ".join(f"{y%100}:{a:+.1f}/{b:+.1f}" for y,a,b in zip(g.index,g[x],g[x+'+'])))
S = ["снятие РАВНЫХ вершин","снятие вершины","МОДЕЛЬ: снятие → CHoCH → ордер-блок","ордер-блок после CHoCH","ордер-блок в премиуме","случайно"]
print("год: сделка / сверх случайного")
for s in S:
    z = A[A["сетап"]==s]; dn = z[z["ниже MA50д"]==True]; top = dn[dn["ранг"]>=.7]
    for x in "CDE": yr(s,z,x); yr(s+" + тренд вниз",dn,x); yr(s+" + тренд вниз + оборот верх 30%",top,x)
