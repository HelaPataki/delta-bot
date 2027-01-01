import pandas as pd,glob,re
fs=sorted(glob.glob("server_data/book/*_wide.csv.gz"));print(len(fs),fs[-1])
d=pd.concat([pd.read_csv(f,on_bad_lines="skip",low_memory=False) for f in fs]);d=d[pd.to_numeric(d.t,errors="coerce").notna()]
for c in d.columns:
    if c!="sym": d[c]=pd.to_numeric(d[c],errors="coerce")
nc=set(re.findall(r"[^\s,]+",open("results/candle15_brk/noncoin.txt").read()));d=d[~d.sym.isin(nc)&~d.sym.str.replace("USDT","").isin(nc)&d.sym.str.endswith("USDT")]
d["t"]=d.t*(1000 if d.t.max()<1e11 else 1);d=d.sort_values(["sym","t"]).reset_index(drop=True);d.to_pickle("/tmp/wide.pkl");print(d.shape,d.sym.nunique());print(d.iloc[[0,-1]].T.to_string());print(d.isna().mean().round(3).to_dict())
