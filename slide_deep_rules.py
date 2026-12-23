import numpy as np, pandas as pd, json, os, io, contextlib, warnings; warnings.filterwarnings("ignore")
P = pd.read_pickle("/tmp/deep2.pkl"); D = 86400000; hd = 14
with contextlib.redirect_stdout(io.StringIO()): import alts_down as AD
gap = pd.Series(AD.X["альты−BTC 30д"].to_numpy(), np.asarray(AD.ix)); P["обгон"] = P.t.map(gap)
rk = lambda k: P[k].groupby(P.t).rank(pct=True); T_, V_, C_ = rk("оборот"), rk("объём к пику90"), rk("объём красных/зелёных30"); P["сумма3"] = T_ + V_ + C_
import history as H
fdv = json.load(open("results/slide26/fdv.json")) if os.path.exists("results/slide26/fdv.json") else {}
P["выпущено"] = P.s.map({s: (lambda z: min(1, z["circ"] / (z.get("max") or z.get("total"))) if z and z.get("circ") and (z.get("max") or z.get("total")) else np.nan)(fdv.get(H.base_asset(s))) for s in P.s.unique()}); print("FDV известен", P["выпущено"].notna().mean().round(2))
def rep(nm, M, score=None, top=None):
    x = P[M & P["ш14"].notna()]
    if score is not None: x = x.assign(z=score[x.index]).sort_values(["t", "z"], ascending=[True, False]); x = x[x.groupby("t").cumcount() < top]
    else: x = x.sort_values(["t", "s"])
    last = {}; K = []
    for i, s, t in zip(x.index, x.s, x.t):
        if t - last.get(s, 0) >= hd * D: K.append(i); last[s] = t
    X = P.loc[K]; o = []
    for a in range(2021, 2027):
        z = X[X.y == a]
        if len(z) < 8: o.append(f"{a}: n{len(z)}"); continue
        o.append(f"{a}: {z['ш14'].mean():+.1f}/{(z['ш14'] - z['фон14']).groupby(z.t // (hd * D)).mean().mean():+.1f} ({len(z)})")
    e = (X["ш14"] - X["фон14"]).groupby(X.t // (hd * D)).mean(); w = X["ш14"].groupby(X.t // (hd * D)).mean(); print(f"{nm:52s} всего {w.mean():+.1f}±{w.std() / len(w) ** .5:.1f} сверх {e.mean():+.1f}±{e.std() / len(e) ** .5:.1f} плюс {(X['ш14'] > 0).mean():.0%} | " + " ".join(o))
al = pd.Series(True, P.index); print("год: шорт/сверх фона (сделок), 14 дней, стоп 20%")
rep("все", al); rep("большой оборот (верх 10%)", T_ >= .9); rep("объём у пика (верх 10%)", V_ >= .9); rep("на красных больше (верх 10%)", C_ >= .9)
rep("все три ≥70%", (T_ >= .7) & (V_ >= .7) & (C_ >= .7)); rep("все три ≥80%", (T_ >= .8) & (V_ >= .8) & (C_ >= .8)); rep("все три ≥70% + ниже MA20", (T_ >= .7) & (V_ >= .7) & (C_ >= .7) & (P["к MA20"] < 0)); rep("все три ≥70% + −15% от хая90", (T_ >= .7) & (V_ >= .7) & (C_ >= .7) & (P["от хая90"] < -.15)); rep("тихая: оборот и пик ≤30%", (T_ <= .3) & (V_ <= .3))
rep("сумма трёх, топ-3 в день", al, P["сумма3"], 3)
for a, b in ((0, .3), (.3, .6), (.6, .95), (.95, 1.01)): rep(f"выпущено {a:.0%}–{b:.0%} (2025–26)", P["выпущено"].between(a, b) & (P.y >= 2025))
rep("выпущено <30% и все три ≥60%", (P["выпущено"] < .3) & (T_ >= .6) & (V_ >= .6) & (C_ >= .6) & (P.y >= 2025))
for g in (0, 8, 12, 16): rep(f"альты обогнали BTC ≥{g}: все", P["обгон"] >= g); rep(f"альты обогнали BTC ≥{g}: топ-5 модели", (P["обгон"] >= g) & P["мод14"].notna(), P["мод14"], 5); rep(f"альты обогнали BTC ≥{g}: сумма трёх топ-5", P["обгон"] >= g, P["сумма3"], 5)
rep("обгон <0: топ-5 модели", (P["обгон"] < 0) & P["мод14"].notna(), P["мод14"], 5)
