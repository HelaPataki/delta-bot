import numpy as np, pandas as pd
g,F,A=pd.read_pickle("/tmp/bk.pkl");d=pd.read_pickle("/tmp/wide.pkl");H=3600000
rc=d.assign(h=d.t//H*H).groupby(["sym","h"])[["bid_reach_pct","ask_reach_pct"]].min().min(axis=1).rename("reach").reset_index();g=g.merge(rc,on=["sym","h"],how="left").set_index(g.index);full=g.reach>=10;print("стакан виден до 10% у",full.mean())
day=g.h//(24*H)
def se(w):
    z=g[w].groupby(day[w]).xr.mean();return f"{g.xr[w].mean():+.2f} (по дням {z.mean():+.2f}±{z.std()/len(z)**.5:.2f}, плюс {(z>0).mean():.0%} из {len(z)}; медиана {g.xr[w].median():+.2f}; монет {g.sym[w].nunique()}, топ-5 монет = {g.sym[w].value_counts(normalize=True).head(5).sum():.0%})"
for k,ths in {"перекос 10%":(1.5,2.06,2.78),"перекос 5%":(1.5,2,2.5),"перекос 2%":(1.5,1.75,2.36),"перекос 10% к обычному":(1.18,1.3,1.45)}.items():
    for t in ths:
        for n,p in (("1",A),("2",~A)): w=(F[k]>=t)&p&full;print(k,f"≥{t}",n,se(w),"рывок ×",round(g.P[w].mean()/g.P[p&full].mean(),2),"монет",g[w&g.P].sym.nunique())
# внутри монеты: убираем постоянную разницу монет
x=g.xr-g.groupby("sym").xr.transform("mean");
for k in ("перекос 10%","перекос 5%","перекос 2%"): print("внутри монеты",k,[round(x[(F[k]>=F[k].quantile(.9))&p&full].mean(),2) for p in (A,~A)])
# сделка: первый сигнал за 3 дня, вход через час, стоп 15, +50/10 или 24/72 ч, −0,2%
M=d.assign(h=d.t//H*H).groupby(["sym","h"]).mid.agg(["first","max","min","last"]).reset_index();GM={s:z for s,z in M.groupby("sym")}
def tr(s,h,m=72,st=15,a=50,cb=10):
    z=GM[s];z=z[z.h>h].head(m)
    if len(z)<m*.9:return None
    e=z["first"].iloc[0];pk=e
    for hi,lo in zip(z["max"],z["min"]):
        sl=max(e*(1-st/100),pk*(1-cb/100) if pk>=e*(1+a/100) else 0)
        if lo<=sl:return (sl/e-1)*100-.2
        pk=max(pk,hi)
    return (z["last"].iloc[-1]/e-1)*100-.2
B=g[["sym","h"]].drop_duplicates()
def strat(w,nm):
    q=g[w&full].sort_values(["sym","h"]);keep=[];L={}
    for i,s,h in zip(q.index,q.sym,q.h):
        if h-L.get(s,0)>=72*H:keep.append(i);L[s]=h
    q=q.loc[keep];q["r3"]=[tr(s,h) for s,h in zip(q.sym,q.h)];q=q.dropna(subset=["r3"]);print(nm," | ".join(f"{n}: {z.r3.mean():+.2f}±{z.r3.std()/max(len(z),1)**.5:.2f} мед {z.r3.median():+.1f} без 3 лучших {z.r3.sort_values()[:-3].mean():+.2f} (n{len(z)})" for n,z in (("1",q[A[q.index]]),("2",q[~A[q.index]]))))
rng=np.random.default_rng(0);strat(pd.Series(rng.random(len(g))<.02,g.index),"случайные часы      ")
for k,t in (("перекос 10%",2.06),("перекос 10%",2.78),("перекос 2%",1.75),("перекос 2%",2.36),("перекос 10% к обычному",1.3),("перекос 10% к обычному",1.45),("покупки −10% к обычному",1.51)): strat(F[k]>=t,f"{k} ≥{t}".ljust(30))
