import pandas as pd, glob
H=3600*1000
Wl=pd.concat([pd.read_csv(f) for f in sorted(glob.glob('/home/claude/delta-bot/server_data/book/*_walls.csv.gz'))])
E=pd.read_pickle('/tmp/bk/E.pkl')
print(Wl.event.value_counts().to_dict())
c=[]
for e in E.itertuples():
    x=Wl[(Wl.sym==e.sym)&(Wl.t>=e.t0-6*H)&(Wl.t<e.t0)]
    y=Wl[(Wl.sym==e.sym)&(Wl.t>=e.t0)&(Wl.t<e.t0+3*H)]
    c.append((len(x)>0, x[(x.side=='ask')&(x.event=='съели')].notional.sum(), x[(x.side=='ask')&(x.event=='сняли')].notional.sum(), y[(y.side=='ask')&(y.event=='съели')].notional.sum(), y[(y.side=='ask')&(y.event=='сняли')].notional.sum()))
c=pd.DataFrame(c,columns=['видно','съели до','сняли до','съели старт','сняли старт']); print(len(c), 'видно стены за 6ч до старта:', c.видно.sum()); print(c[c.видно].median().round(0).to_dict())
