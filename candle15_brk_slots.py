"""Ордер над верхом 15м ×100+ с толпой в шортах — в связке (½, макс 2, последним, слот занят весь срок)."""
import glob, warnings; warnings.filterwarnings("ignore")
s_ = open("reserve_check.py").read(); exec(s_[:s_.index("for HRS in")]); HRS = 12; K["разблокировка"] = .5
A = pd.concat([pd.read_csv(f) for f in sorted(glob.glob("results/candle15_brk/y*.csv.gz"))]).reset_index(drop=True); A = A[A["л мин"].notna() & (pd.to_datetime(A.t, unit="ms").dt.year == y)].copy(); B0 = Z.copy(); A["м"] = A.s if B0["монета"].str.endswith("USDT").mean() > .5 else A.s.str[:-4]
def go(nm, w=None, c=None, days=1):
    global Z, CT
    Z = B0
    if w is not None:
        g = A[w].dropna(subset=[c]); t0 = (g.t + g["л мин"] * 60000).astype("int64"); K["св"], MAXS["св"], PR["св"] = .5, 2, 5.9
        Z = pd.concat([B0, pd.DataFrame({"стратегия": "св", "монета": g["м"], "вход": t0, "выход": t0 + days * 86400000, "r": g[c]})], ignore_index=True)
    CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); R = [sim(Z, i, .15, .5) for i in range(500)]; e = np.array([r[0] for r in R])
    print(f"{y} {nm:34s} средний ${np.median(e):7,.0f} 5% ${np.percentile(e,5):6,.0f} худш ${e.min():6,.0f} | сделок {np.mean([sum(p[3]=='св' for p in r[3]) for r in R]):.0f}", flush=True)
go("бот сейчас"); go("+ все свечи с10 т20 1д", A.x > 0, "л с10 т20 1д"); f = (A["л толпа"] < .7) & (A["л мин"] <= 60)
go("+ толпа<0.7, ≤1ч, с15 т15 1д", f, "л с15 т1R 1д"); go("+ толпа<0.5 с10 т20 3д", A["л толпа"] < .5, "л с10 т20 3д", 3); go("+ толпа<0.5 с15 т30 7д", A["л толпа"] < .5, "л с15 т30 7д", 7)
