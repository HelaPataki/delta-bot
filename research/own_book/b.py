import pandas as pd, numpy as np
H=3600*1000
W=pd.read_pickle('/tmp/bk/W.pkl'); P=pd.read_pickle('/tmp/bk/P.pkl')
T0=W.t.min()
ev=[]
for r in P.itertuples():
    w=W[(W.sym==r.монета)&(W.t<=r.t)&(W.t>=r.t-24*H)]
    if len(w)<20: continue
    i=w.mid.idxmin(); j=w.mid.idxmax()
    tmin,tmax=W.t[i],W.t[j]
    rise=W.mid[j]/W.mid[i]-1
    if tmin<tmax and rise>=0.25:
        ev.append((r.монета,tmin,tmax,rise*100,r.t))
E=pd.DataFrame(ev,columns=['sym','t0','tmax','rise','det']).sort_values('t0')
E=E[~(E.groupby('sym').t0.diff()<72*H)]
print('пампов вверх:',len(E),' с 72ч истории:',(E.t0-T0>=72*H).sum(),' с 24ч:',(E.t0-T0>=24*H).sum())
eps=1
for a,b in [('bid1','ask1'),('bid2','ask2'),('bid5','ask5')]: W[f'imb{a[3:]}']=np.log((W[a]+eps)/(W[b]+eps))
for c in ['bid2','ask2','bid5','ask5','spread_bp']: W['l'+c]=np.log(W[c]+eps)
W['askwall_rel']=np.log((W.ask_wall+eps)/(W.ask_med+eps)); W['bidwall_rel']=np.log((W.bid_wall+eps)/(W.bid_med+eps))
# зоны пампов (любые строки журнала) исключаем из базы
P=pd.read_pickle('/tmp/bk/P.pkl')
W['zone']=False
for r in P.itertuples():
    m=(W.sym==r.монета)&(W.t>r.t-96*H)&(W.t<r.t+48*H); W.loc[m,'zone']=True
F=['imb1','imb2','imb5','lbid2','lask2','lbid5','lask5','lspread_bp','askwall_rel','bidwall_rel']
base=W[~W.zone].groupby('sym')[F].median()
X=W.join(base,on='sym',rsuffix='_b')
for f in F: X[f]=X[f]-X[f+'_b']
X=X[['t','sym','zone','mid']+F]
X['blk']=X.t//(6*H)
C=X[~X.zone].groupby(['sym','blk'])[F].median()   # контроль: 6-часовые блоки обычной жизни
rows=[]
for e in E.itertuples():
    for name,a,b in [('-72…-48ч',-72,-48),('-48…-24ч',-48,-24),('-24…-6ч',-24,-6),('-6…0ч',-6,0),('0…+3ч (старт)',0,3)]:
        x=X[(X.sym==e.sym)&(X.t>=e.t0+a*H)&(X.t<e.t0+b*H)]
        if len(x)>=3: rows.append(dict(sym=e.sym,окно=name,**x[F].median().to_dict()))
R=pd.DataFrame(rows)
pd.set_option('display.width',250)
order=['-72…-48ч','-48…-24ч','-24…-6ч','-6…0ч','0…+3ч (старт)']
print('Средние отклонения от обычного уровня монеты (лог; 0.1 ≈ +10%). Контроль = обычные 6-ч блоки:')
t=R.groupby('окно')[F].mean().reindex(order); t.loc['КОНТРОЛЬ']=C[F].mean(); t['n']=list(R.groupby('окно').size().reindex(order))+[len(C)]
print(t.round(3).to_string())
print('\nДоля пампов, у которых признак выше 80-го перцентиля контроля:')
q=C[F].quantile(.8); q2=C[F].quantile(.2)
print((R.groupby('окно')[F].apply(lambda d:(d>q).mean()*100)).reindex(order).round(0).to_string())
print('\n… ниже 20-го перцентиля:')
print((R.groupby('окно')[F].apply(lambda d:(d<q2).mean()*100)).reindex(order).round(0).to_string())
E.to_pickle('/tmp/bk/E.pkl'); X.to_pickle('/tmp/bk/X.pkl'); C.to_pickle('/tmp/bk/C.pkl')
print(E.assign(t0=pd.to_datetime(E.t0,unit='ms')).head(40).round(1).to_string())
