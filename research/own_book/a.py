import pandas as pd, numpy as np, glob
H=3600*1000
W=pd.concat([pd.read_csv(f) for f in sorted(glob.glob('/home/claude/delta-bot/server_data/book/*_wide.csv.gz'))])
W=W.sort_values(['sym','t']).reset_index(drop=True)
print('wide', len(W), W.sym.nunique(), pd.to_datetime(W.t.min(),unit='ms'), pd.to_datetime(W.t.max(),unit='ms'))
P=pd.read_csv('/home/claude/delta-bot/server_data/pumps.csv')
P['t']=pd.to_datetime(P['замечен (Киев)'],format='%d.%m.%Y %H:%M').dt.tz_localize('Europe/Kyiv').map(lambda x:int(x.timestamp()*1000))
print(P['за 24ч %'].describe().round(1).to_dict())
W.to_pickle('/tmp/bk/W.pkl'); P.to_pickle('/tmp/bk/P.pkl')
