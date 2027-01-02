import pandas as pd, numpy as np, re
x=pd.read_parquet("results/crypto_gap/all.parquet");nc=set(re.findall(r"[^\s,]+",open("results/candle15_brk/noncoin.txt").read()));x=x[~x.s.isin(nc)&~x.s.str.replace("USDT","").isin(nc)];x["y"]=pd.to_datetime(x.t,unit="ms").dt.year
x=x[x["полн"]&(x.q7>=1e6/1)];print("строк",len(x),x.s.nunique(),"без фандинга",(~x["фанд"]).mean())
def L(q,c="r"):
    b=q.groupby("t")[c].mean();return f"n{len(q):6d} недель {len(b):3d} закрыт {q['закрыт'].mean():.0%} ср {q[c].mean():+.2f} (по неделям {b.mean():+.2f}±{b.std()/max(len(b),1)**.5:.2f}) мед {q[c].median():+.2f} плюс {(q[c]>0).mean():.0%} худший ход мед {q['худш'].median():.0f}%"
W=x[(x["дни"]=="utc")&(x.wd==0)]
print("2026 все",L(W[W.y==2026]));print("2026 Киев",L(x[(x["дни"]=="kyiv")&(x.y==2026)]))
for sd,n in((1,"лонг (упала)"),(-1,"шорт (выросла)")): print("2026",n,L(W[(W.y==2026)&(W.sd==sd)]))
B=[(3,5),(5,10),(10,20),(20,40),(40,999)]
for a,b in B:
    for sd,n in((1,"лонг"),(-1,"шорт")): print("2026",a,b,n,L(W[(W.y==2026)&(W.sd==sd)&(W.w.abs()>=a)&(W.w.abs()<b)]))
print("\nгоды");
for y in range(2021,2027): print(y,"все",L(W[W.y==y]));print("    лонг",L(W[(W.y==y)&(W.sd==1)]));print("    шорт",L(W[(W.y==y)&(W.sd==-1)]))
print("\nконтроль: день входа (0=пн), 2026 / 2021–25")
for wd in range(7): q=x[(x["дни"]=="utc")&(x.wd==wd)];print(wd,L(q[q.y==2026]),"|",L(q[q.y<2026])[:110])
print("\nстопы, выходные");
for c in("r","r7","ст10","ст15","ст20","ст30","ст50"): print(c,{y:(round(W[W.y==y][c].mean(),2),round(W[(W.y==y)&(W.sd==1)][c].mean(),2),round(W[(W.y==y)&(W.sd==-1)][c].mean(),2)) for y in(2023,2024,2025,2026)})
q=W[(W.y==2026)];print("не закрылись: ср",q[~q["закрыт"]].r.mean(),"закрылись ср",q[q["закрыт"]].r.mean(),"за сколько часов",q[q["закрыт"]]["ч"].median(),"худшие",q.r.nsmallest(5).tolist());print("закрыты за 24/48/72ч",[(q["закрыт"]&(q["ч"]<=h)).mean().round(2) for h in(24,48,72)]);print(x[(x.s=="ICNTUSDT")&(x.t>=1798000000000)&(x.wd==0)].T.to_string())
m=q.groupby(pd.to_datetime(q.t,unit="ms").dt.month).r.agg(["mean","count"]).round(1);print(m.T.to_string())
W[["s","t","y","w","sd","r","r7","закрыт","ч","худш","ст10","ст15","ст20","ст30","ст50","q7"]].to_csv("results/crypto_gap/weekend.csv.gz",index=False)
