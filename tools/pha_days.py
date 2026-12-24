import io,zipfile,urllib.request as u,pandas as pd
B="https://data.binance.vision/data/";C="ot o h l c v ct q n bv bq x".split()
def z(p,names=None):
    try: d=u.urlopen(B+p,timeout=60).read()
    except Exception as e: print("нет",p,e); return None
    return pd.read_csv(zipfile.ZipFile(io.BytesIO(d)).open(zipfile.ZipFile(io.BytesIO(d)).namelist()[0]),header=None,names=names,low_memory=False)
def k(m,i,ms):
    a=[z(f"{m}/monthly/klines/PHAUSDT/{i}/PHAUSDT-{i}-2026-{x}.zip",C) for x in ms]; a=pd.concat([x for x in a if x is not None]); a=a.apply(pd.to_numeric,errors="coerce").dropna(subset=["ot"])
    a["t"]=pd.to_datetime(a.ot.where(a.ot<1e14,a.ot/1000),unit="ms"); return a.reset_index(drop=True)
for m,n in (("futures/um","ФЬЮЧ"),("spot","СПОТ")):
    try: d=k(m,"1d",["07","08","09"])
    except Exception as e: print(n,e); continue
    d["дельта%"]=(2*d.bq/d.q-1)*100; d["x20"]=d.q/d.q.shift(1).rolling(20).median(); d["$M"]=d.q/1e6; d["M шт"]=d.v/1e6; d["купили$M"]=d.bq/1e6; d["продали$M"]=(d.q-d.bq)/1e6
    print(n);print(d[(d.t>="2026-09-04")&(d.t<="2026-09-24")][["t","o","h","l","c","M шт","$M","купили$M","продали$M","дельта%","x20","n"]].round(5).to_string())
h=k("futures/um","1h",["09"]); h["дельта%"]=(2*h.bq/h.q-1)*100; h["$M"]=h.q/1e6
print(h[h.t.dt.strftime("%d").isin(["09","11"])][["t","o","h","l","c","$M","дельта%"]].round(5).to_string())
for d in range(7,22):
    x=z(f"futures/um/daily/metrics/PHAUSDT/PHAUSDT-metrics-2026-09-{d:02d}.zip")
    if x is not None:
        x.columns=x.iloc[0]; x=x[1:]; f=lambda c:[round(float(x[c].dropna().iloc[i]),3) for i in (0,-1)]; print(d,"OI млн шт",[round(v/1e6,1) for v in f("sum_open_interest")],"L/S все",f("count_long_short_ratio"),"топ",f("sum_toptrader_long_short_ratio"))
