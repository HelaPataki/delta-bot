import numpy as np, pandas as pd
R = pd.read_csv("results/skip_trades/payments.csv.gz"); X = pd.read_csv("results/skip_trades/trades.csv"); R["нет"] = -R["ставка"] + R["ход"] - .1
Q = R[(R["ставка"] <= -.3) & R["нет"].notna()].copy(); Q["гр"] = pd.cut(-Q["ставка"], [.299, .6, 1, 1.5, 9]); print("ПО ВЫПЛАТАМ (ставка → чистая польза)"); print(Q.groupby("гр", observed=True).agg(n=("нет", "size"), монет=("монета", "nunique"), ставка=("ставка", "mean"), ход=("ход", "mean"), польза=("нет", "mean"), медиана=("нет", "median"), плюс=("нет", lambda v: (v > 0).mean())).round(3).to_string()); print(Q.groupby(["стратегия", "год", "гр"], observed=True)["нет"].agg(["mean", "size"]).round(2).unstack().to_string())
print("\nПО СДЕЛКАМ: прибавка к итогу сделки, % цены (к «держать и платить»)"); has = X[X.id.isin(Q.id)]
for th in (-.3, -.5, -.6, -.8, -1, -1.25, -1.5, -2):
    s = Q[Q["ставка"] <= th].groupby("id")["нет"].sum(); v = X.id.map(s).fillna(0); w = v[v != 0]; e = w.std() / max(1, len(w)) ** .5
    print(f"порог {th}: сделок с пропуском {len(w)}, на такую сделку {w.mean():+.2f}±{e:.2f}, на все {v.mean():+.3f} | " + " ".join(f"{a} {y}: {v[(X['стратегия']==a)&(X['год']==y)].mean():+.2f}" for a in ("upbit", "новости", "делистинг") for y in (2025, 2026)) + f" | без 3 лучших {w.sort_values()[:-3].sum():+.1f}, всего {w.sum():+.1f}, без 3 худших {w.sort_values()[3:].sum():+.1f}")
b = Q[Q["ставка"] <= -1]; print("\n≤ −1%: по монетам", b.groupby("монета")["нет"].agg(["sum", "size"]).round(1).sort_values("sum").T.to_string())
f = R[R["ставка"] <= -.3].groupby("id")["ставка"].sum(); print("\nсделок, где большие выплаты вообще были:", len(f), "из", len(X), "средняя сумма выплат", f.mean().round(1))
