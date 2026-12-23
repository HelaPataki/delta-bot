"""Памп «кто + когда»: топ-3 по годам, фон BTC, концентрация, слоты бота (−0,5%, пропуски 15%, 300 прогонов)."""
import io, contextlib, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()):
    exec(open("combo_final_sim.py").read().split("cut = X[")[0]); exec(open("pump_when_an.py").read().split("\nif __name__")[0])
import alts_down as AD
btc = pd.Series(AD.X["BTC к MA50 %"].to_numpy(), np.asarray(AD.ix)); alt = pd.Series(AD.X["альты 30д %"].to_numpy(), np.asarray(AD.ix)); D_ = 86400000
for z in A.values(): z["btc"] = (z.day - D_).map(btc); z["alt"] = (z.day - D_).map(alt)
b = A["base"]; r = A["rich"]
def line(nm, z, x): g = z.groupby("w")[x].mean(); print(f"{nm:44s} {x:14s} {z[x].mean():+.2f}±{g.std()/len(g)**.5:.2f} без 1% лучших {z[x].sort_values()[:-max(1,len(z)//100)].mean():+.2f} плюс {(z[x]>0).mean():.0%} | " + " ".join(f"{y%100}:{q[x].mean():+.1f}({len(q)})" for y, q in z.groupby("год")))
J = {}
for s in ("Р5О3","Р8","Р8О3","Р12","Р12О3"):
    m = b[(b["сигнал"] == s) & (b.rk <= 3)].merge(r[(r["сигнал"] == s) & (r.rk <= 10)][["s","day"]], on=["s","day"]); J[s] = m
    line(s+" согласны топ-3/топ-10", m, "с8 п15/15 7д"); m2 = b[(b["сигнал"] == s) & (b.rk <= 10)].merge(r[(r["сигнал"] == s) & (r.rk <= 10)][["s","day"]], on=["s","day"]); line(s+" согласны топ-10/топ-10", m2, "с8 п15/15 7д"); m3 = b[(b["сигнал"] == s) & (b.rk <= 3)].merge(r[(r["сигнал"] == s) & (r.rk <= 3)][["s","day"]], on=["s","day"]); line(s+" согласны топ-3/топ-3", m3, "с8 п15/15 7д")
    z = b[(b["сигнал"] == s) & (b.rk <= 3) & (b.day >= pd.Timestamp("2025-07-01").value//10**6)]; line(s+" топ-3 первой, тот же период", z, "с8 п15/15 7д")
print("монеты", J["Р12"].s.value_counts().head(8).to_dict(), "дней с 2+", (J["Р12"].groupby("day").size() >= 2).sum())
XX = {y: pd.read_csv(f"results/combo_final{y}_trades.csv") for y in (2025, 2026)}; PR["pw"] = 9; H1 = XX[2026]["выход"].max()

for s, x, w, mx in [(None, None, 1, 1)] + [(s, x, w, mx) for s in ("Р8О3","Р12") for x in ("с8 п10/10 3д","с8 п15/15 7д") for w, mx in ((.25,2),(.5,2))]:
    o = []; K["pw"] = w; MAXS["pw"] = mx
    for y in XX:
        Z = XX[y]
        if s: q = J[s]; q = q[q["год"] == y]; Z = pd.concat([Z, pd.DataFrame({"стратегия":"pw","монета":q.s,"вход":q.t,"выход":q[x+" до"],"r":q[x]})]).reset_index(drop=True)
        e = np.array([sim(Z, i, .15)[:2] for i in range(300)]); o.append(f"{y}: {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} пр {np.median(e[:,1]):.0f}%")
    print(s, x, w, mx, " | ".join(o), flush=True)

