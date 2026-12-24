"""Разбор results/big_day/all.parquet: по годам, против случайных входов в те же дни; одна сделка на сигнал (первое подходящее событие)."""
import numpy as np, pandas as pd
import glob; x = pd.concat(pd.read_parquet(f) for f in sorted(glob.glob("results/big_day/parts/**/*.parquet", recursive=True))); x["y"] = pd.to_datetime(x.t, unit="ms").dt.year; x = x[x.y >= 2021]; OUTS = [c for c in x if c.startswith("с") and "т" in c and c.endswith("д")]
print("строк", len(x), "монет", x.s.nunique(), "сигналов ×8/×10/×17/×25", [x[x.x >= n].groupby(["s", "t0"]).ngroups for n in (8, 10, 17, 25)]); C = x[x["вид"] == "случайно"]
E = {"с10 т20 7д": "10/20 7д", "с15 тп 14д": "15/подв 14д", "с20 т30 14д": "20/30 14д", "с30 т0 14д": "30/без 14д"}
def first(z): return z.sort_values("t").drop_duplicates(["s", "t0"])
def line(z, c0):
    if len(z) < 25: return f"n={len(z)}"
    p = []
    for c, n in E.items():
        a, b = z[z.y <= 2024][c].dropna(), z[z.y >= 2025][c].dropna(); f = lambda v: f"{v.mean():+5.1f}±{v.std()/max(len(v),1)**.5:.1f}" if len(v) > 9 else "  —  "; k = f"{c0[c0.y<=2024][c].mean():+.1f}/{c0[c0.y>=2025][c].mean():+.1f}"; p.append(f"{n} {f(a)} {f(b)} (сл {k})")
    return f"n={len(z):5d} " + " | ".join(p)

print("ОБНОВЛЕНИЕ ТЕЛОМ: первый день, закрывшийся за телом сигнальной свечи; вход по закрытию дня")
q0 = x[(x["вид"] == "день") & (x["ур"] == "тело") & (~x["внутри"].astype(bool))]
for X in (10, 17, 25):
    q = q0[q0.x >= X]; f = first(q[q["вход"] == "против"])[["s", "t0", "t"]]; m = q.merge(f, on=["s", "t0", "t"])
    for T in (2, 3, 4):
        z = m[(m["вход"] == "против") == (m["об день"] < T)]; print(f"×{X} T={T} ВСЁ: {line(z, C[C.x>=X])}")
        for kr, kn in ((1, "низ"), (-1, "верх")):
            for w in ("против", "по"):
                y = z[(z["край"] == kr) & (z["вход"] == w)]; print(f"   {kn} {w}: {line(y, C[(C.x>=X)&(C['напр']==(kr if w=='против' else -kr))])}")
p = q0[(q0.s == "PHAUSDT") & (q0.t0 == 1788998400000) & (q0["день"] <= 3)]; print(p[["край", "вход", "день", "об день", *E]].to_string())
