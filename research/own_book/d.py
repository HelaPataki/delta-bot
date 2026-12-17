import pandas as pd, numpy as np, glob
H=3600*1000
L=pd.concat([pd.read_csv(f) for f in sorted(glob.glob('/home/claude/delta-bot/server_data/book/*_liq.csv.gz'))])
E=pd.read_pickle('/tmp/bk/E.pkl'); E=E[E.t0>=L.t.min()+24*H]
span=(L.t.max()-L.t.min())/H
out=[]
for e in E.itertuples():
    l=L[L.sym==e.sym]
    per_h=l.notional.sum()/span
    for a,b,n in [(-24,-6,'-24…-6'),(-6,0,'-6…0'),(0,3,'0…+3')]:
        x=l[(l.t>=e.t0+a*H)&(l.t<e.t0+b*H)]
        out.append(dict(окно=n,к_обычному=(x.notional.sum()/(b-a))/(per_h+1e-9),шорты=(x[x.side=='BUY'].notional.sum()),лонги=x[x.side=='SELL'].notional.sum()))
R=pd.DataFrame(out); print(len(E),'пампов'); print(R.groupby('окно').к_обычному.median().round(2)); print(R.groupby('окно')[['шорты','лонги']].median().round(0))
print('доля пампов без единой ликвидации за -6…0ч:', round((R[R.окно=='-6…0'].шорты+R[R.окно=='-6…0'].лонги==0).mean()*100))
