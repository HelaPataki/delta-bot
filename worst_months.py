"""2026 по месяцам: худший прогон, 5% худших, средний и худшее значение каждого месяца. Бот как сейчас (L3 подвижный стоп, ⚡ 5 дней, сквиз), $100."""
import pandas as pd, numpy as np, io, contextlib
s_ = open("hold_slots.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index('BB = {}')])
Z = mk({"L3f": 120}); Z = Z[Z.y == 2026]; print("сделок", len(Z), Z["стратегия"].value_counts().to_dict(), "входы", pd.to_datetime(Z["вход"].min(), unit="ms"), pd.to_datetime(Z["вход"].max(), unit="ms"))
print("сделок по месяцам", Z.groupby(pd.to_datetime(Z["вход"], unit="ms").dt.month).size().to_dict())
Z = Z[["стратегия", "монета", "вход", "выход", "r"]].reset_index(drop=True); q = src.replace("eq - sum(o[2] for o in op) - 10.3)", "eq - sum(o[2] for o in op) - 10.3, 500)"); assert q != src; exec(q)   # потолок $1000 на сделку, как в боте
N = 2000
def bym(p):
    d = pd.DataFrame(p, columns=["t", "eq", "g", "s"]); t = pd.to_datetime(d.t, unit="ms"); d["m"] = t.dt.month.where(t.dt.year == 2026, 12); return d.groupby("m").eq.last().reindex(range(1, 13)).ffill().fillna(100.).values
for sl in (.5, 1.):
    R = [sim(Z, i, .15, sl) for i in range(N)]; E = np.array([bym(r[3]) for r in R]); e = E[:, -1]; o = np.argsort(e); G = (E / np.column_stack([np.full(N, 100.), E[:, :-1]]) - 1) * 100
    print(f"\n=== −{sl}%: сред {np.median(e):,.0f} 5% {np.percentile(e,5):,.0f} худший {e.min():,.0f}; просадка худшего прогона {R[o[0]][1]:.0f}% мин депозит {R[o[0]][2]:.0f}; просадка: медиана {np.median([r[1] for r in R]):.0f} макс {max(r[1] for r in R):.0f}; минус за год {(e<100).mean():.1%}")
    print("мес | худший прогон $ % | 5%-прогон $ % | средний прогон $ % | этот месяц отдельно: худш / 5% / медиана | доля минусовых")
    w, f, m = o[0], o[int(N * .05)], o[N // 2]
    for k in range(12): print(f"{k+1:2d} | {E[w,k]:6,.0f} {G[w,k]:+5.0f} | {E[f,k]:6,.0f} {G[f,k]:+5.0f} | {E[m,k]:6,.0f} {G[m,k]:+5.0f} | {G[:,k].min():+5.0f} {np.percentile(G[:,k],5):+5.0f} {np.median(G[:,k]):+5.0f} | {(G[:,k]<0).mean():.0%}")
    p = pd.DataFrame(R[w][3], columns=["t", "eq", "g", "s"]); p["m"] = pd.to_datetime(p.t, unit="ms").dt.month; print("худший прогон, вклад:", p.pivot_table(index="m", columns="s", values="g", aggfunc="sum").round(0).fillna(0).astype(int).to_string())
