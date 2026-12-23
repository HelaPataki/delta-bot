import io, contextlib, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()):
    exec(open("ta_short_an.py").read().split('if __name__')[0]); import alts_down as AD
D = 86400000; day = (A.t // D) * D - D                                       # последний ЗАКРЫТЫЙ день
A["обгон"] = day.map(pd.Series(AD.X["альты−BTC 30д"].to_numpy(), np.asarray(AD.ix))); A["альты30"] = day.map(pd.Series(AD.X["альты 30д %"].to_numpy(), np.asarray(AD.ix))); A["btc50"] = day.map(pd.Series(AD.X["BTC к MA50 %"].to_numpy(), np.asarray(AD.ix)))
A["ранг оборота"] = A.groupby(day)["оборот"].rank(pct=True)
F = A[A["сетап"] == "ложный пробой максимума"].copy(); dbl = A[A["сетап"] == "двойная вершина"]; rnd = A[A["сетап"] == "случайно"]
def yr(nm, z, x="C"):
    g = z.groupby("w")[[x, x + "+"]].mean(); s = f"{nm:50s} n{len(z):6d} неделя {g[x].mean():+.2f}±{g[x].std() / len(g) ** .5:.2f} сверх {g[x + '+'].mean():+.2f}±{g[x + '+'].std() / len(g) ** .5:.2f} плюс {(z[x] > 0).mean():.0%} |"
    print(s + " ".join(f"{a}:{v[x].mean():+.1f}/{v[x + '+'].mean():+.1f}({len(v)})" for a, v in z.groupby("y")))
dn = F["ниже MA50д"].astype(str) == "True"
yr("случайно", rnd); yr("ложный пробой", F); yr("ложный пробой, тренд вниз", F[dn]); yr("тренд вверх", F[~dn])
yr(" вниз, выход A", F[dn], "A"); yr(" вниз, выход D", F[dn], "D"); yr(" вниз, выход B", F[dn], "B")
yr(" вниз + объём ≥2", F[dn & (F["объём x"] >= 2)]); yr(" вниз + объём <2", F[dn & (F["объём x"] < 2)]); yr(" вниз + RSI ≥65", F[dn & (F.rsi >= 65)]); yr(" вниз + RSI <60", F[dn & (F.rsi < 60)])
yr(" вниз + ход30 < −20", F[dn & (F["ход30"] < -20)]); yr(" вниз + ход30 ≥ −10", F[dn & (F["ход30"] >= -10)]); yr(" вниз + оборот верх 30%", F[dn & (F["ранг оборота"] >= .7)]); yr(" вниз + оборот низ 50%", F[dn & (F["ранг оборота"] < .5)])
yr(" вниз + альты обогнали BTC ≥5", F[dn & (F["обгон"] >= 5)]); yr(" вниз + альты отстали", F[dn & (F["обгон"] < 0)]); yr(" вниз + альты растут", F[dn & (F["альты30"] > 0)]); yr(" вниз + альты падают", F[dn & (F["альты30"] <= 0)]); yr(" вниз + BTC ниже MA50", F[dn & (F["btc50"] < 0)]); yr(" вниз + BTC выше MA50", F[dn & (F["btc50"] >= 0)])
yr("двойная вершина", dbl); yr("двойная вершина, тренд вниз, A", dbl[dbl["ниже MA50д"].astype(str) == "True"], "A")
k = dbl[["s", "t"]].merge(F[["s", "t"]].rename(columns={"t": "tf"}), on="s"); k = k[(k.t - k.tf).between(0, 14 * D)]; m = pd.MultiIndex.from_frame(dbl[["s", "t"]]).isin(pd.MultiIndex.from_frame(k[["s", "t"]])); yr("двойная вершина + был ложный пробой (GIGGLE) A", dbl[m], "A"); yr("  то же, C", dbl[m], "C")
print("в день сигналов", (len(F[dn & (F.y == 2026)]) / 355), "сколько в один день макс", F[dn].groupby(F.t // D).size().describe().round(1).to_dict()); print("GIGGLE май", A[(A.s == "GIGGLEUSDT") & A.t.between(1777593600000, 1780272000000)].assign(d=lambda x: pd.to_datetime(x.t, unit="ms"))[["d", "сетап", "A", "B", "C", "D", "ниже MA50д"]].query("сетап!='случайно'").to_string(index=False))
F[dn].to_csv("/tmp/sfp.csv", index=False)
