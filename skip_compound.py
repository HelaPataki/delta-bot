"""2026, $100, сложный %, как бот до 24.12 (+ корейский памп не добавлен): три правила для выплат. Нехватка залога считается по-настоящему:
свободные деньги = депозит + убыток этой сделки − залоги остальных; если на прежний объём не хватает — старый код бросает сделку, новый открывает, на сколько хватает (≥ половины)."""
import io, contextlib, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()): exec(open("combo_final_sim.py").read().split("cut = X[")[0])
T_ = pd.read_csv("results/skip_trades/trades.csv"); P_ = pd.read_csv("results/skip_trades/payments.csv.gz"); P_ = P_.merge(T_[["id", "цена входа"]], on="id"); _s = pd.read_csv("results/skip_trades/stops.csv").set_index("id")["стоп t"]; P_ = P_[~(P_.t >= P_.id.map(_s))].copy(); P_["x"] = P_["цена"] / P_["цена входа"]; f_ = pd.read_csv("results/upbit_listing/upbit_funding_payments.csv.gz"); f_ = f_[f_["ставка %"] <= -.3].groupby(["монета", "вход"]).size()
PAY = {(t.стратегия, t.монета, t.вход): g for t, g in ((t, P_[P_.id == t.id].sort_values("t")) for t in T_.itertuples()) if len(g)}
def prep(X):
    X = X.copy(); u = X["стратегия"] == "upbit"; X.loc[u, "r"] -= .06 * np.array([f_.get((a, b), 0) for a, b in zip(X.loc[u, "монета"], X.loc[u, "вход"])]); X["pp"] = [[(int(a), b, c, d) for a, b, c, d in zip(g.t, g["ставка"], g["ход"], g.x)] if (g := PAY.get((s, m, v))) is not None else [] for s, m, v in zip(X["стратегия"], X["монета"], X["вход"])]; return X
def run(Z, seed, th, refit, drop=.15, slip=.5, start=100.):
    g = np.random.default_rng(seed); Y = Z[g.random(len(Z)) > drop]; Y = Y.assign(z=g.random(len(Y)), p=Y["стратегия"].map(PR)).sort_values(["вход", "p", "z"]); eq = pk = start; dd = 0.; op = []; n = [0, 0, 0]
    def fin(o, r):
        nonlocal eq, pk, dd; eq += o["m"] * 2 * (r - slip) / 100; op.remove(o); pk = max(pk, eq); dd = max(dd, 1 - eq / pk)
    def step(t):
        ev = sorted([(o["e"], 1, id(o), o, None) for o in op if o["e"] <= t] + [(q[0], 0, id(o), o, q) for o in op for q in o["pp"] if q[0] <= t and q[0] < o["e"] and q[0] > o["last"]], key=lambda a: a[:3])
        for tt, kind, _, o, q in ev:
            if o not in op: continue
            if kind: fin(o, o["done"] + o["fr"] * (o["r"] + o["net"] - o["at"])); continue
            o["last"] = tt; _, rate, mv, x = q; o["f"] += rate                                       # f — сумма ставок с начала (для цены «сейчас»)
            if rate > th or not (mv == mv and x == x): continue
            if refit in ("pre", "inf"):                                                              # проверка залога ДО закрытия (с запасом 3% на ход цены); inf — денег всегда хватает
                nw = (1 - x) * 100 + o["f"] - rate + o["net"]; c_ = eq + o["m"] * 2 * (o["done"] + o["fr"] * (nw - o["at"]) - .1) / 100 - sum(w["m"] for w in op if w is not o)
                if refit == "pre" and o["m"] * o["fr"] * x * 1.03 > c_: n[1] += 1; continue
                o["net"] += -rate + mv * x - .1; n[0] += 1; continue
            o["net"] += -rate + mv * x - .1; n[0] += 1; now = (1 - x) * 100 + o["f"] + o["net"]; tot = o["done"] + o["fr"] * (now - o["at"]); cash = eq + o["m"] * 2 * tot / 100 - sum(v["m"] for v in op if v is not o); need = o["m"] * o["fr"] * x * (1 + mv / 100)
            if need > cash:
                q_ = cash * .96 / need if refit else 0; n[1] += 1
                if q_ < .5: n[2] += 1; fin(o, tot)
                else: o["done"], o["at"] = tot, now; o["fr"] *= q_
    for v in Y.itertuples(index=False):
        step(v.вход); s = v.стратегия; k = K.get(s, 1.); u = sum(o["k"] for o in op)
        if v.монета in [o["c"] for o in op] or (s in MAXS and sum(o["s"] == s for o in op) >= MAXS[s]) or (s == "новости" and sum(o["k"] for o in op if o["s"] == s) + k > 1 + 1e-9): continue
        if k == 1 and u + k > 4 + 1e-9 and 4 - u >= .5 - 1e-9: k = 4 - u
        m = min((eq - 10) / 4 * k, eq - sum(o["m"] for o in op) - 10.3)
        if u + k > 4 + 1e-9 or m < 2.5: continue
        op.append(dict(e=v.выход, r=v.r, m=m, c=v.монета, s=s, k=k, pp=v.pp, net=0., f=0., fr=1., done=0., at=0., last=0))
    step(10 ** 16); return eq, dd * 100, *n
V = [("держать и платить всегда", -99, True), ("СТАРОЕ: от 0,3%, при нехватке бросить", -.3, False), ("от 0,3%, при нехватке меньше объём", -.3, True), ("от 1%, при нехватке бросить", -1, False), ("НОВОЕ: от 1%, при нехватке меньше объём", -1, True), ("от 0,3%, денег всегда хватает (проверка)", -.3, "inf"), ("от 1%, денег всегда хватает (проверка)", -1, "inf"), ("от 0,3%, не хватает — держать", -.3, "pre"), ("от 0,6%, не хватает — держать", -.6, "pre"), ("от 1%, не хватает — держать", -1, "pre"), ("от 1,5%, не хватает — держать", -1.5, "pre")]
if __name__ == "__main__":
    for y in (2026, 2025):
        Z = prep(pd.read_csv(f"results/combo_final{y}_trades.csv")); print(f"\n{y}, старт $100, 1000 прогонов (−0,5%, пропуски 15%)"); B = {}
        for nm, th, rf in V:
            e = np.array([run(Z, i, th, rf) for i in range(1000)]); B[nm] = e[:, 0]; print(f"{nm:42s} средний {np.median(e[:,0]):7,.0f} | 5% {np.percentile(e[:,0],5):6,.0f} | худший {e[:,0].min():6,.0f} | просадка {np.median(e[:,1]):.0f}% | закрытий {e[:,2].mean():.0f}, нехватка залога {e[:,3].mean():.1f}, брошено {e[:,4].mean():.1f}", flush=True)
        for nm in B: print(f"   к «держать»: {nm:42s} лучше в {(B[nm] > B[V[0][0]]).mean():.0%}, отношение {np.median(B[nm] / B[V[0][0]]):.2f} | к СТАРОМУ: лучше в {(B[nm] > B[V[1][0]]).mean():.0%}, {np.median(B[nm] / B[V[1][0]]):.2f}")
