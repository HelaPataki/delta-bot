"""Smart Money в слотах бота: «снятие равных вершин» и модель «снятие → CHoCH → ордер-блок» как добавка. 2025 и 2026, −0,5%, пропуски 15%, 400 прогонов."""
import io, contextlib, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()):
    exec(open("combo_final_sim.py").read().split("cut = X[")[0]); exec(open("smc_years.py").read().split('print("год')[0])
import alts_down as AD
D_ = 86400000; A["btc50"] = ((A.t//D_)*D_-D_).map(pd.Series(AD.X["BTC к MA50 %"].to_numpy(), np.asarray(AD.ix)))
XX = {y: pd.read_csv(f"results/combo_final{y}_trades.csv") for y in (2025, 2026)}
T = A[(A["ниже MA50д"]==True)&(A["ранг"]>=.7)]
Q = T[T["сетап"]=="снятие РАВНЫХ вершин"]; M_ = T[T["сетап"]==S[2]]
for nm,z in (("равные, BTC<MA50",Q[Q.btc50<0]),("равные, BTC>=MA50",Q[Q.btc50>=0]),("модель, BTC<MA50",M_[M_.btc50<0])):
    for x in "CD": yr(nm,z,x)
PR["smc"] = 9
def add(X, M, x): return pd.concat([X, pd.DataFrame({"стратегия":"smc","монета":M.s,"вход":M.t.astype("int64"),"выход":(M.t+M[x+"дн"]*D_).astype("int64"),"r":M[x]+.3})]).reset_index(drop=True)
V = [("бот сейчас",None,"C",1,1)] + [(f"+{nm} {x} вес {w} до {m}",M,x,w,m) for nm,M in (("равные",Q),("равные BTC<MA50",Q[Q.btc50<0]),("модель",M_)) for x in "CD" for w,m in ((.25,2),(.5,1))]
for nm,M,x,w,m in V:
    K["smc"]=w; MAXS["smc"]=m; o=[]
    for y in (2025,2026):
        Z = XX[y] if M is None else add(XX[y], M[M.y==y], x)
        e=np.array([sim(Z,i,.15)[:2] for i in range(400)]); o.append(f"{y}: {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} худ {e[:,0].min():5,.0f} пр {np.median(e[:,1]):.0f}%")
    print(f"{nm:38s} "+" | ".join(o), flush=True)
