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
for X in (10, 17):
    for vid, vs in (("касание", ("об день", "об 1ч")), ("день", ("об день",))):
        for v in vs:
            print(f"\n##### сигнал ×{X}+, вход {vid}, объём по «{v}»")
            q = x[(x.x >= X) & (x["вид"] == vid) & (x["ур"] == "тело")]
            for kr, kn in ((1, "НИЗ"), (-1, "ВЕРХ")):
                for w in ("против", "по"):
                    sd = kr if w == "против" else -kr; c0 = C[(C.x >= X) & (C["напр"] == sd)]
                    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 4), (4, 99), (0, 3), (3, 999)):
                        z = q[(q["край"] == kr) & (q["вход"] == w) & (q[v] >= lo) & (q[v] < hi)]; print(f"{kn} {w:6s} {'ЛОНГ' if sd>0 else 'ШОРТ'} ×{lo}–{hi}: {line(first(z), c0)}")
print("\n##### ПРАВИЛО АНАСТАСИИ целиком: первый выход за тело с любого края; <T против, ≥T по")
for X in (10, 17, 25):
    for vid, v in (("касание", "об день"), ("касание", "об 1ч"), ("день", "об день")):
        for dmin in (1, 2):
            for T in (2, 3, 4):
                q = x[(x.x >= X) & (x["вид"] == vid) & (x["ур"] == "тело") & (x["день"] >= dmin)].dropna(subset=[v]); f = first(q[q["вход"] == "против"])[["s", "t0", "t"]]; m = q.merge(f, on=["s", "t0", "t"]); m = m[(m["вход"] == "против") == (m[v] < T)].drop_duplicates(["s", "t0"]); print(f"×{X} {vid} {v} день≥{dmin} T={T}: {line(m, C[C.x>=X])}")
