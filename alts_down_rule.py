"""Правило «альты перегрелись относительно BTC» и соседи: сделки без наложений, по годам; стоп корзины 15%; хедж лонгом BTC; 4 случайных монеты вместо всей корзины."""
from alts_down import *
Lo, Hh, Cc = W["l"], W["h"], c
def trades(M, h, stop=None, hedge=False, pick=None, seed=0):
    g = np.random.default_rng(seed); out = []; i = 0; idx = np.flatnonzero(np.asarray(M) & ok); nx = -1; n = len(ix); O = o.to_numpy(); C = c.to_numpy(); HH = Hh.to_numpy(); F_ = f.to_numpy(); al = alt.to_numpy(); bi = c.columns.get_loc("BTCUSDT")
    for i in idx:
        if i < nx or i + h >= n: continue
        js = np.flatnonzero(al[i] & np.isfinite(O[i + 1]) & np.isfinite(C[i + 1]))
        if pick: js = g.choice(js, pick, replace=False)
        e = O[i + 1, js]; P_ = pd.DataFrame(C[i + 1:i + h + 1, js]).ffill().to_numpy(); fs = np.cumsum(F_[i + 1:i + h + 1, js], axis=0); H_ = HH[i + 1:i + h + 1, js]
        if pick:                                                     # стоп на каждой монете 25%
            rs = []
            for a in range(len(js)):
                w = np.flatnonzero(H_[:, a] >= e[a] * 1.25); rs.append(-25 + fs[w[0], a] - .3 if len(w) else (1 - P_[-1, a] / e[a]) * 100 + fs[-1, a] - .3)
            rv, k = np.mean(rs), h
        else:
            path = (1 - np.minimum(P_ / e, 3)).mean(axis=1) * 100 + fs.mean(axis=1); k = h
            if stop and (path <= -stop).any(): k = int(np.argmax(path <= -stop)) + 1
            rv = path[k - 1] - .3
        if hedge: rv += (C[i + k, bi] / O[i + 1, bi] - 1) * 100 - .1
        out.append((y[i], rv, dt[i])); nx = i + k
    return pd.DataFrame(out, columns=["y", "r", "d"])
def show(nm, T):
    s = lambda z: f"{z.mean():+.1f}±{z.std() / max(1, len(z)) ** .5:.1f} (n{len(z)}, +{(z > 0).mean():.0%})" if len(z) > 2 else f"n{len(z)}"
    print(f"{nm:52s} 21-24 {s(T.r[T.y <= 2024]):28s} 25-26 {s(T.r[T.y >= 2025]):28s} | " + " ".join(f"{k}:{v.r.mean():+.1f}({len(v)})" for k, v in T.groupby("y")) + f" худш {T.r.min():.0f}")
R3, R1 = X["альты−BTC 30д"], X["альты−BTC 14д"]; lowq = X["оборот альтов 7/30"] <= .85
for h in (7, 14):
    show(f"всегда шорт, {h}д", trades(ok, h))
    for th in (5, 8, 12, 16, 20): show(f"альты−BTC 30д ≥ {th}%, {h}д", trades(R3 >= th, h))
    for th in (5, 8, 12): show(f"альты−BTC 14д ≥ {th}%, {h}д", trades(R1 >= th, h))
    show(f"30д ≥12% и начали падать (3д<0), {h}д", trades((R3 >= 12) & (X["альты 3д %"] < 0), h)); show(f"30д ≥12% и BTC ниже MA20, {h}д", trades((R3 >= 12) & (X["BTC к MA20 %"] < 0), h)); show(f"30д ≥8% и объём падает, {h}д", trades((R3 >= 8) & lowq, h)); show(f"объём альтов падает, {h}д", trades(lowq, h)); show(f"объём падает и BTC ниже MA50, {h}д", trades(lowq & (X["BTC к MA50 %"] < 0), h))
    show(f"ХЕДЖ 30д ≥12%, {h}д", trades(R3 >= 12, h, hedge=True)); show(f"ХЕДЖ всегда, {h}д", trades(ok, h, hedge=True)); show(f"СТОП15 30д ≥12%, {h}д", trades(R3 >= 12, h, stop=15))
T = trades(R3 >= 12, 7); print(T.groupby(T.d.dt.strftime("%Y-%m")).r.agg(["size", "mean"]).round(1).T.to_string())
v = [trades(R3 >= 12, 7, pick=4, seed=k) for k in range(60)]; print("4 случайных альта, стоп 25%:", {a: round(np.mean([t.r[(t.y >= lo) & (t.y <= hi)].mean() for t in v]), 2) for a, lo, hi in (("21-24", 2021, 2024), ("25-26", 2025, 2026))}, "разброс итога по наборам 25-26", np.percentile([t.r[t.y >= 2025].mean() for t in v], [5, 95]).round(1))
print("сейчас:", dt[-1].date(), X.iloc[-1][["альты−BTC 30д", "альты−BTC 14д", "альты 30д %", "BTC 30д %", "BTC к MA50 %", "оборот альтов 7/30", "доля альтов > MA20 %"]].round(1).to_dict())
