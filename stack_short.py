# Лесенка имбалансов вниз → шорт (06.12.2026): из footprint_candles, стоп за хаем свечи, тейк 1/1,5/2/3R по 1h/4h свечам.
# Фильтры подбирались на 2025, проверка на 2026. Итог: перевес не переносится (см. results/stack_short/grid.csv).
import pandas as pd, numpy as np, itertools
A=pd.read_csv('results/footprint/footprint_candles.csv.gz')
FEE=0.1
out=[]
for (sym,tf),g in A.groupby(['symbol','tf']):
    g=g.sort_values('t').reset_index(drop=True)
    o,h,l,c=(g[x].to_numpy() for x in 'ohlc')
    n=len(g); hz=48 if tf=='1h' else 12
    ema=pd.Series(c).ewm(span=50,adjust=False).mean().to_numpy()
    ret24=pd.Series(c).pct_change(24 if tf=='1h' else 6).to_numpy()*100
    med=g.vol_med24.to_numpy()
    idx=np.flatnonzero(g.stack_dn.to_numpy()>=3)
    for i in idx:
        if i+1>=n: continue
        e=c[i]; stop=h[i]*1.0005; risk=(stop/e-1)*100
        if not (0.3<=risk<=10): continue
        res={}
        for R in (1,1.5,2,3):
            tp=e*(1-R*risk/100); r=None
            for k in range(i+1,min(n,i+1+hz)):
                if h[k]>=stop: r=-risk; break
                if l[k]<=tp: r=R*risk; break
            if r is None: r=(1-c[min(n-1,i+hz)]/e)*100
            res[R]=(r-FEE)/risk
        rng=h[i]-l[i]
        out.append(dict(sym=sym,tf=tf,t=g.t[i],год=int(g['год'][i]),stack=g.stack_dn[i],vr=g.vol[i]/med[i] if med[i]==med[i] and med[i]>0 else np.nan,
            dv=g.delta[i]/g.vol[i], pos=(c[i]-l[i])/rng if rng>0 else .5, red=c[i]<o[i], trend=np.sign(c[i]-ema[i]), r24=ret24[i], risk=risk,
            **{f'{R}R':v for R,v in res.items()}))
T=pd.DataFrame(out); T.to_csv('results/stack_short/trades.csv.gz',index=False)
print(len(T), T.groupby(['tf','год']).size())
