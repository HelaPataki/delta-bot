import pandas as pd, numpy as np
X=pd.read_csv("results/unlock_exit/all.csv.gz");V=[c for c in X.columns if c.startswith(("т","ст","бу","подв")) and c not in("тейк",)]
P=["2021–24","2025","2026"];B="т10 6д"
print("сверка с прежним r:",(X[X.r.notna()][B]-X[X.r.notna()].r).describe()[["mean","50%","min","max"]].round(2).to_dict())
r=[]
for v in V:
    z={"в":v}
    for p in P: g=X[X["п"]==p][v];z[p]=g.mean()
    z["+/-"]=min(z[p]-X[X["п"]==p][B].mean() for p in P); d=X[X["п"].isin(P)]; k=d[v]-d[B]; z["разн"]=k.mean();z["±"]=k.std()/len(k)**.5; z["плюс%"]=(d[v]>0).mean()*100; z["дней"]=d["ч "+v].mean()/24; z["живые"]=X[X["п"]=="живые"][v].mean();r.append(z)
r=pd.DataFrame(r).round(2);pd.set_option("display.width",200)
print(r[r["в"]==B].to_string());print("ЛУЧШИЕ по худшей прибавке");print(r.sort_values("+/-",ascending=False).head(15).to_string());print("по средней разнице");print(r.sort_values("разн",ascending=False).head(12).to_string())
print(r[r["в"].str.match(r"т\d+ 6д|т10 \dд|ст|бу|т10,")].to_string())
d=X[X["п"].isin(P)]
print("\nдоходили до +a%, но тейк 10 не взяли: чем кончили")
for a in(5,6,7,8,9):
    g=d[(d["макс ход"]>=a)];h=g[g["макс ход"]<10];print(a,"дошли",len(g),"взяли тейк",(g[B]>8).sum(),"не взяли",len(h),"среднее не взявших",h[B].mean().round(1),"минус у",(h[B]<0).sum(),"стоп",(h[B]<-13).sum(),"| всех дошедших держать",g[B].mean().round(2),"закрыть на a",a-.1)
L=X[X["п"]=="живые"];print(L.assign(д=pd.to_datetime(L["вход"],unit="ms").dt.strftime("%d.%m"))[["монета","д","макс ход","против",B,"т5 6д","т6 6д","т7 6д","т8 6д","бу5 т10 6д","бу7 т10 6д","подв5/3 т10 6д","подв7/3 т10 6д","т10 3д","т10 4д","т10 5д"]].round(1).to_string())
