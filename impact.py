"""Сколько сдвинет цену рыночный ордер $N: по широкому стакану сервера, монеты из журнала бота и из сигналов истории."""
import pandas as pd, numpy as np, glob
d = pd.concat([pd.read_csv(f, usecols=["t","sym","mid","spread_bp","bid_reach_pct","ask_reach_pct","bid0.5","ask0.5","bid1","ask1","bid2","ask2","bid5","ask5"]) for f in sorted(glob.glob("server_data/book/*_wide.csv.gz"))[-7:]])
print("снимков", len(d), "монет", d.sym.nunique(), pd.to_datetime([d.t.min(), d.t.max()], unit="ms"))
live = set(pd.read_csv("server_data/trader_trades.csv")["монета"]) | {"ATUSDT","WOOUSDT","RESOLVUSDT","ONDOUSDT","NOTUSDT"}
P = pd.read_csv("results/hold/paths.csv.gz"); P = P[(P.v=="нов") & (P.y==2026)]; hist = P[["монета","стратегия"]]
def cost(z, side, N):      # средняя цена исполнения хуже середины, %, равномерно внутри корзин
    L = [0,.5,1,2,5]; C = np.column_stack([np.zeros(len(z))]+[z[f"{side}{k}"].values for k in ("0.5","1","2","5")]).astype(float); left = np.full(len(z), float(N)); s = np.zeros(len(z))
    for i in range(4):
        w = np.maximum(C[:,i+1]-C[:,i],0); q = np.minimum(left,w); fr = np.divide(q,w,out=np.zeros(len(z)),where=w>0); s += q*(L[i]+fr*(L[i+1]-L[i])/2); left -= q
    s += left*7; return s/N
for nm, z in (("все монеты", d), ("монеты сделок бота", d[d.sym.isin(live)]), ("сигналы 2026 (вес по сделкам)", d.merge(hist.groupby("монета").size().rename("w").reset_index().rename(columns={"монета":"sym"}), on="sym"))):
    m = np.minimum(z["bid0.5"], z["ask0.5"]); w = z["w"].values if "w" in z else np.ones(len(z))
    def wq(v, q): o = np.argsort(v); c = np.cumsum(w[o]); return v[o][np.searchsorted(c, q*c[-1])]
    print(f"\n{nm}: монет {z.sym.nunique()}; стоит в ±0,5% (меньшая сторона): 10% тонких ${wq(m.values,.1):,.0f}, медиана ${wq(m.values,.5):,.0f}; в ±1%: 10% ${wq(np.minimum(z.bid1,z.ask1).values,.1):,.0f}, медиана ${wq(np.minimum(z.bid1,z.ask1).values,.5):,.0f}")
    for N in (80, 620, 1250, 2500, 5000, 12500, 25000):
        c = np.maximum(cost(z,"bid",N), cost(z,"ask",N)); print(f"  ордер ${N:6,}: доля стакана ±1% {wq((N/np.minimum(z.bid1,z.ask1).clip(lower=1)).values,.5):5.1%} (у тонких {wq((N/np.minimum(z.bid1,z.ask1).clip(lower=1)).values,.9):.0%}) | потеря на входе медиана {wq(c,.5):.2f}% , у 10% тонких {wq(c,.9):.2f}%, средняя {np.average(c,weights=w):.2f}%")
