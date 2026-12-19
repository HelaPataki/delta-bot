# основа: сделки боевых стратегий 2026 (из /tmp/combo_fs.py, сохранено 19.12)
import pandas as pd, numpy as np, sys
MIN=60000; H=3600000
def main_trades(year):
    A=pd.read_csv("results/trail_test/trail_test_all.csv.gz"); A=A[A["год"]==year].copy()
    b=pd.read_csv("results/oos2/oos2_signals.csv.gz"); b["k"]=b["вход"]//MIN*MIN
    ex=b.set_index(["стратегия","монета","k"])["родной выход"].to_dict()
    T=pd.read_csv("results/cycle_trades/trades.csv.gz")
    for d in (T[(T["стратегия"]=="листинг")&(T["время"]=="час листинга")&(T["тейк"]==15)&(T["безубыток"])],
              T[(T["стратегия"]=="разблокировка")&(T["время"]=="00 UTC")&(T["тейк"]==10)]):
        for r in d.itertuples(index=False): ex[(r.стратегия,r.symbol,int(r.t)//MIN*MIN)]=int(r.выход_t)
    A["выход"]=[ex.get((s,m,int(v))) for s,m,v in zip(A["стратегия"],A["монета"],A["вход"])]
    A=A.dropna(subset=["выход"])
    A["r"]=np.where(A["стратегия"]=="лонг",A["трейлинг 1.0/0.75"],A["как сейчас"])
    return A[["стратегия","монета","вход","выход","r"]]
