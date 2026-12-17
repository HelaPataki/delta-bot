import pandas as pd, numpy as np
H=3600*1000
X=pd.read_pickle('/tmp/bk/X.pkl'); E=pd.read_pickle('/tmp/bk/E.pkl')
X['blk']=X.t//(6*H)
B=X.groupby(['sym','blk'])[['askwall_rel','lask2','lbid2','imb5']].median().reset_index()
B['end']=(B.blk+1)*6*H
st=E.groupby('sym').t0.apply(list).to_dict()
B['pump24']=[any(0<=t-e<24*H for t in st.get(s,[])) for s,e in zip(B.sym,B.end)]
q=B[['askwall_rel','lask2','lbid2']].quantile(.2)
base=B.pump24.mean()*100
for name,m in {'стены продавца малы':B.askwall_rel<q.askwall_rel,'продаж до +2% мало':B.lask2<q.lask2,
 'оба + покупок больше':(B.askwall_rel<q.askwall_rel)&(B.lask2<q.lask2)&(B.imb5>0),'стакан тонкий с обеих сторон':(B.lask2<q.lask2)&(B.lbid2<q.lbid2)}.items():
    print(f'{name}: блоков {m.sum()}, памп в след. 24ч {B[m].pump24.mean()*100:.2f}% (обычно {base:.2f}%)')
