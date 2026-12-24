"""Разбор: крайняя толпа в шортах → лонг без условия объёма и с ним."""
import numpy as np, pandas as pd, sys
x = pd.read_csv("results/crowd_short/all.csv.gz"); x["y"] = pd.to_datetime(x.t, unit="ms").dt.year; x["d"] = x.t // 86400000; x = x.sort_values(["s", "t"]).reset_index(drop=True); c = "с15 тп"; H = "дн " + c
print("строк", len(x), "монет", x.s.nunique(), "дней с L/S<0,5:", (x.ls < .5).sum())
def nd(z, c=c):
    last = {}; k = []; h = z["дн " + c].fillna(14) if "дн " + c in z else pd.Series(14, z.index)
    for i, s, t, q in zip(z.index, z.s, z.t, h):
        if t >= last.get(s, 0): k.append(i); last[s] = t + q * 86400000
    return z.loc[k]
def st(z, c=c):
    v = z[c].dropna()
    if len(v) < 15: return f"n={len(v):4d}" + " " * 26
    g = (v - v.mean()).groupby(z.d.loc[v.index]).sum(); return f"{v.mean():+5.2f}±{(g**2).sum()**.5/len(v):.2f} n={len(v):5d} +{(v>0).mean():.0%} б5% {v.sort_values()[:-max(1,len(v)//20)].mean():+.1f}"
def L(nm, z, c=c): y = nd(z.sort_values("t"), c if "дн " + c in z else "с15 тп"); print(f"{nm:46s} {st(y[y.y<=2024], c)} | {st(y[y.y>=2025], c)} | " + " ".join(f"{k%100}:{g[c].mean():+.1f}({len(g)})" for k, g in y.groupby("y")), flush=True)
liq = x.q20 >= 1
print("== толпа без условий"); L("контроль L/S≥1 (4%)", x[liq & (x.ls >= 1)])
for lo, hi in ((0, .3), (.3, .4), (.4, .5), (.5, .6), (.6, .8), (.8, 1)): L(f"L/S {lo}–{hi}", x[liq & (x.ls >= lo) & (x.ls < hi)])
E = x[liq & (x.ls < .5)]; print("== L/S<0,5 + условия")
for n, v in {"первый день (вчера ≥0,5)": E.lsp >= .5, "день вверх >0": E.r1 > 0, "день вверх >5%": E.r1 > 5, "день вверх >15%": E.r1 > 15, "день вниз": E.r1 < 0, "день вниз >5%": E.r1 < -5, "7 дней >+30%": E.r7 > 30, "7 дней >+100%": E.r7 > 100, "7 дней −10…+10": E.r7.between(-10, 10), "7 дней <−10%": E.r7 < -10, "новый макс 10 дней": E.hi10 > 0, "объём дня <×1": E.x < 1, "объём дня ×1–3": E.x.between(1, 3), "объём дня ×3–10": E.x.between(3, 10), "объём дня >×10": E.x > 10, "был ×10 за 10 дней": E.xm10 >= 10, "был ×10 и объём ≥×3": (E.xm10 >= 10) & (E.x >= 3), "был ×10, объём ≥×3, вверх": (E.xm10 >= 10) & (E.x >= 3) & (E.r1 > 0), "НЕ было ×10 за 10 дней": E.xm10 < 10, "НЕ было ×5 за 10 дней": E.xm10 < 5, "НЕ было ×10, вверх >5%": (E.xm10 < 10) & (E.r1 > 5), "НЕ было ×10, объём ≥×3, вверх": (E.xm10 < 10) & (E.x >= 3) & (E.r1 > 0), "OI вырос": E.oi1 > 0, "OI упал >5%": E.oi1 < -5, "топ (деньги) L/S>1": E.topv > 1, "топ (деньги) L/S<0,8": E.topv < .8, "оборот20 <$10M": E.q20 < 10, "оборот20 $10–50M": E.q20.between(10, 50), "оборот20 >$50M": E.q20 > 50}.items(): L(n, E[v])
print("== L/S≥1 (контроль) при тех же условиях объёма"); Z = x[liq & (x.ls >= 1)]
L("был ×10, объём ≥×3, вверх, L/S≥1", Z[(Z.xm10 >= 10) & (Z.x >= 3) & (Z.r1 > 0)])
print("== выходы и задержка: L/S<0,5 и L/S<0,5 + был ×10, ≥×3")
G = E[(E.xm10 >= 10) & (E.x >= 3)]
for e in ("с10 тп", "с15 тп", "с20 тп", "с30 тп", "с10 т20", "с20 т30", "с15 т0", "+1ч", "+4ч", "+12ч"): L(f"все {e}", E, e); L(f"  с объёмом {e}", G, e)
