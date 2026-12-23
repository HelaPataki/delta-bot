import io, contextlib
exec(open("upbit_pump_an.py").read().split("\nif __name__")[0])
import pandas as pd, numpy as np
for s in ("d40 p15 v5","d50 p15 v5","d50 p20 v5"):
    z=v[v["сигнал"]==s]; print()
    for a,b in ((0,3),(3,5),(5,10),(10,20),(20,1e9)): line(f"{s} крат {a}–{b:.0f}", z[(z["крат"]>=a)&(z["крат"]<b)])
    line(s+" крат ≥5", z[z["крат"]>=5]); line(s+" крат ≥5 7д", z[z["крат"]>=5],"с30 7д")
# правило первого прогона в слотах
f=pd.read_csv("results/upbit_more/volume.csv.gz"); f["год"]=pd.to_datetime(f.t,unit="ms").dt.year
with contextlib.redirect_stdout(io.StringIO()): exec(open("combo_final_sim.py").read().split("cut = X[")[0])
XX={y:pd.read_csv(f"results/combo_final{y}_trades.csv") for y in (2025,2026)}; PR["кп"]=5.5; H=3600000
def go(nm,z,w):
    o=[]
    for y in XX:
        Z=XX[y]
        if z is not None: K["кп"]=w; q=z[z["год"]==y]; Z=pd.concat([Z,pd.DataFrame({"стратегия":"кп","монета":q["монета"],"вход":q["вх"].astype("int64"),"выход":q["вых"].astype("int64"),"r":q["r"]})]).reset_index(drop=True)
        e=np.array([sim(Z,i,.15)[:2] for i in range(400)]); o.append(f"{y}: {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} худ {e[:,0].min():5,.0f} пр {np.median(e[:,1]):.0f}%")
    print(f"{nm:44s} "+" | ".join(o),flush=True)
go("бот",None,1)
a=f[(f["сигнал"]=="сутки ×5, доля ≥50%")&(f["ход24"]>=15)]; a=a.assign(вх=a.t,вых=a.t+72*H,r=a["шорт 72ч"]).dropna(subset=["r"])
b=v[(v["сигнал"]=="d50 p15 v5")&(v["крат"]>=5)]; b=b.assign(вх=b.t,вых=b["с30 3д выход"],r=b["с30 3д"]).dropna(subset=["r"])
c_=v[(v["сигнал"]=="d50 p20 v5")&(v["крат"]>=5)]; c_=c_.assign(вх=c_.t,вых=c_["с30 3д выход"],r=c_["с30 3д"]).dropna(subset=["r"])
for w in (.5,1): go(f"свежее пересечение объёма, рост ≥15, вес {w}",a,w); go(f"все условия, крат≥5, рост ≥15, вес {w}",b,w); go(f"то же, рост ≥20, вес {w}",c_,w)
k=a[["монета","t"]].merge(v[v["сигнал"]=="d50 p15 v5"][["монета","t"]],on="монета"); print("совпали час в час", (k.t_x==k.t_y).sum(), "из",len(a))
