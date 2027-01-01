import numpy as np, pandas as pd
g,F,A=pd.read_pickle("/tmp/bk.pkl");d=pd.read_pickle("/tmp/wide.pkl");H=3600000;g["xm"]=g.r-g.groupby("h").r.transform("mean");day=g.h//(24*H)
M=d.assign(h=d.t//H*H).groupby(["sym","h"]).mid.agg(["first","max","min","last"]).reset_index();GM={s:z for s,z in M.groupby("sym")}
def sh(s,h,m,st):
    z=GM[s];z=z[z.h>h].head(m)
    if len(z)<m*.9:return None
    e=z["first"].iloc[0]
    return -st-.2 if (z["max"]>=e*(1+st/100)).any() else (1-z["last"].iloc[-1]/e)*100-.2
def strat(w,nm,m,st):
    q=g[w].sort_values(["sym","h"]);keep=[];L={}
    for i,s,h in zip(q.index,q.sym,q.h):
        if h-L.get(s,0)>=m*H:keep.append(i);L[s]=h
    q=q.loc[keep];q["x"]=[sh(s,h,m,st) for s,h in zip(q.sym,q.h)];q=q.dropna(subset=["x"]);o=[]
    for z in (q[A[q.index]],q[~A[q.index]]): b=z.groupby(z.h//(24*H)).x.mean();o.append(f"{z.x.mean():+.2f} (по дням {b.mean():+.2f}±{b.std()/len(b)**.5:.2f}) мед {z.x.median():+.1f} n{len(z)}")
    print("  шорт",m,"ч стоп",st,nm," | ".join(o))
S={"случайно":pd.Series(np.random.default_rng(0).random(len(g))<.02,g.index)}
for k,t in (("покупки −1% к обычному",.58),("покупки −2% к обычному",.63),("покупки −2% к обычному",.5),("покупки −5% к обычному",.66),("перекос 10% к обычному",.7),("перекос 10% к обычному",.6)): S[f"{k} ≤{t}"]=F[k]<=t
S["покупки −2% ≤0,63 а продажи ≥0,9"]=(F["покупки −2% к обычному"]<=.63)&(F["продажи +2% к обычному"]>=.9)
for n,w in S.items():
    o=[]
    for p in (A,~A): z=g[w&p].groupby(day[w&p]).xm.mean();o.append(f"{g.xm[w&p].mean():+.2f} по дням {z.mean():+.2f}±{z.std()/len(z)**.5:.2f} n{(w&p).sum()} монет {g.sym[w&p].nunique()}")
    print(n,"| 24ч против средней:"," | ".join(o));strat(w,"",24,15);strat(w,"",72,15)
# пампы
p=pd.read_csv("server_data/pumps.csv");print("\nпампы из журнала",len(p));W=d.set_index("sym");K=[]
for s in sorted(g.sym[g.P].unique()):
    z=d[d.sym==s].reset_index(drop=True);m=z.mid.to_numpy();t=z.t.to_numpy();best=None
    for i in range(300,len(z)-4,4):
        j=np.searchsorted(t,t[i]+24*H);r=m[i:j].max()/m[i]-1
        if r>=.4 and m[max(0,i-96):i].min()*1.12>=m[i]: best=(i,r);break
    if best is None: continue
    i,r=best;b=z.iloc[max(0,i-288-16):i-16].median(numeric_only=True);o={"монета":s,"старт":pd.to_datetime(t[i]+2*H,unit="ms").strftime("%d.%m %H:%M"),"рост24":round(r*100)}
    for hh in (24,6,1):
        q=z[(z.t>t[i]-hh*H)&(z.t<=t[i])].median(numeric_only=True);o[f"прод2 −{hh}ч"]=round(q.ask2/b.ask2,2);o[f"пок2 −{hh}ч"]=round(q.bid2/b.bid2,2);o[f"пер10 −{hh}ч"]=round(q.bid10/q.ask10/(b.bid10/b.ask10),2)
    K.append(o)
K=pd.DataFrame(K);pd.set_option("display.width",220);print(K.to_string(index=False));print("медианы",K.median(numeric_only=True).to_dict())
