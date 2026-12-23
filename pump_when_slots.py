"""Памп «кто + когда»: топ-3 по годам, фон BTC, концентрация, слоты бота (−0,5%, пропуски 15%, 300 прогонов)."""
import io, contextlib, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()):
    exec(open("combo_final_sim.py").read().split("cut = X[")[0]); exec(open("pump_when_an.py").read().split("\nif __name__")[0])
import alts_down as AD
btc = pd.Series(AD.X["BTC к MA50 %"].to_numpy(), np.asarray(AD.ix)); alt = pd.Series(AD.X["альты 30д %"].to_numpy(), np.asarray(AD.ix)); D_ = 86400000
for z in A.values(): z["btc"] = (z.day - D_).map(btc); z["alt"] = (z.day - D_).map(alt)
b = A["base"]; r = A["rich"]
def line(nm, z, x): g = z.groupby("w")[x].mean(); print(f"{nm:44s} {x:14s} {z[x].mean():+.2f}±{g.std()/len(g)**.5:.2f} без 1% лучших {z[x].sort_values()[:-max(1,len(z)//100)].mean():+.2f} плюс {(z[x]>0).mean():.0%} | " + " ".join(f"{y%100}:{q[x].mean():+.1f}({len(q)})" for y, q in z.groupby("год")))
for s in ("Р12", "Р12О3", "Р8О3", "ПРО"):
    for x in ("с8 п10/10 3д", "с8 п15/15 7д"):
        m = b[(b["сигнал"] == s) & (b.rk <= 3)]; line(s + " топ-3", m, x); line(s + " топ-3, BTC выше MA50", m[m.btc >= 0], x); line(s + " топ-3, BTC ниже MA50", m[m.btc < 0], x)
        j = m.merge(r[(r["сигнал"] == s) & (r.rk <= 10)][["s", "day"]], on=["s", "day"]); line(s + " топ-3 и в топ-10 второй модели", j, x)
XX = {y: pd.read_csv(f"results/combo_final{y}_trades.csv") for y in (2025, 2026)}; PR["pw"] = 9; H1 = XX[2026]["выход"].max()
for nm, s, x, w, mx in [("бот сейчас", None, None, 1, 1)] + [(f"+{s}, {x}, вес {w} до {mx}", s, x, w, mx) for s in ("Р12", "Р8О3") for x in ("с8 п10/10 3д", "с8 п15/15 7д") for w, mx in ((.25, 2), (.25, 4), (.5, 2))]:
    o = []; K["pw"] = w; MAXS["pw"] = mx
    for y in XX:
        Z = XX[y]
        if s: q = b[(b["сигнал"] == s) & (b.rk <= 3) & (b["год"] == y)]; Z = pd.concat([Z, pd.DataFrame({"стратегия": "pw", "монета": q.s, "вход": q.t, "выход": q[x + " до"], "r": q[x]})]).reset_index(drop=True)
        e = np.array([sim(Z, i, .15)[:2] for i in range(300)]); o.append(f"{y}: {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} худ {e[:,0].min():5,.0f} пр {np.median(e[:,1]):.0f}%")
    print(f"{nm:42s} " + " | ".join(o), flush=True)
