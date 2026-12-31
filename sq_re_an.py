import pandas as pd, numpy as np, warnings; warnings.filterwarnings("ignore")
X=pd.read_csv("results/hold/sq_re.csv.gz").sort_values(["монета","вход"]);k=[];last={}
for a in X.index:
    s=X.at[a,"монета"]
    if X.at[a,"вход"]<last.get(s,0): k.append(False);continue
    k.append(True);last[s]=X.at[a,"x"]
X=X[k];M=X[X.y==2099];X=X[X.y<2099];X["п"]=np.where(X.y<2025,"21–24",X.y.astype(str));P=["21–24","2025","2026"]
S=lambda v:f"{v.mean():+6.1f}±{v.std()/max(len(v),1)**.5:4.1f} б3 {v.drop(v.nlargest(3).index).mean() if len(v)>4 else np.nan:+5.1f} n{len(v):3d}"
print("сделок/стопов",{p:(len(z),int(z["стоп"].sum())) for p,z in X.groupby("п")});print("как сейчас   "," | ".join(S(X[X["п"]==p].r) for p in P))
for st in (10,20,25,30,40): print(f"стоп {st}      "," | ".join(S(X[X["п"]==p][f"ст{st} r"]) for p in P))
print("\nсам повторный вход (на сделку)")
for l in ("0.95","1.00","1.05","1.10","макс"):
    for w in (1,3,7,14):
        q=X[X[f"{l} п1 ч"]<=w*24];print(f"уровень {l:4} до {w:2}д"," | ".join(S(q[q["п"]==p][f"{l} п1 r"]) for p in P))
print("\nвторой повтор, 7д");
for l in ("1.00","1.05","макс"): q=X[(X[f"{l} п1 ч"]<=168)&(X[f"{l} п2 ч"]<=168)];print(l," | ".join(S(q[q["п"]==p][f"{l} п2 r"]) for p in P))
print("\nMAGMA");print(M.T.dropna().to_string())
