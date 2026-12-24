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
print("\n##### СПАСЕНИЕ: подбор условий на 2021–24, проверка 2025–26 (одна сделка на сигнал, сверх случайного входа той же стороны и года)")
import itertools
x["верх.тень"] = (1 + x["размах%"] / 100) / (1 + x["тело%"].abs() / 100); W = list(E); res = []
C10 = C[C.x >= 10]; cm = {(sd, y, c): g[c].mean() for (sd, y), g in C10.groupby(["напр", "y"]) for c in W}
base = x[(x.x >= 10) & x["ур"].isin(["тело", "тень"])]
COND = {"день": {"все": None, "2+": lambda d: d["день"] >= 2, "4+": lambda d: d["день"] >= 4}, "цвет": {"все": None, "зел": lambda d: d["зел"], "крас": lambda d: ~d["зел"]}, "внутри": {"все": None, "вернулась": lambda d: d["внутри"], "нет": lambda d: ~d["внутри"]},
        "объём": {"<1": lambda d: d["об день"] < 1, "<2": lambda d: d["об день"] < 2, "<3": lambda d: d["об день"] < 3, "≥3": lambda d: d["об день"] >= 3, "≥4": lambda d: d["об день"] >= 4, "≥8": lambda d: d["об день"] >= 8}, "сигнал": {"×10": None, "×17": lambda d: d.x >= 17, "×40": lambda d: d.x >= 40}, "тело": {"все": None, "<10": lambda d: d["тело%"].abs() < 10, ">25": lambda d: d["тело%"].abs() > 25}}
for (vid, ur, kr, w), g in base.groupby(["вид", "ур", "край", "вход"]):
    M = {k: {n: (np.ones(len(g), bool) if f is None else np.asarray(f(g), bool)) for n, f in v.items()} for k, v in COND.items()}
    g = g.sort_values(["s", "t0", "t"]); M = {k: {n: (np.ones(len(g), bool) if f is None else np.asarray(f(g), bool)) for n, f in v.items()} for k, v in COND.items()}; key = g.groupby(["s", "t0"]).ngroup().to_numpy(); yy = g.y.to_numpy(); sd = int(g["напр"].iloc[0]); V = {c: g[c].to_numpy() for c in W}
    for combo in itertools.product(*[v for v in M.values()]):
        if vid == "касание" and combo[2] != "все": continue
        m = np.logical_and.reduce([M[k][n] for k, n in zip(M, combo)]); i = np.flatnonzero(m)
        if len(i) < 150: continue
        _, u = np.unique(key[i], return_index=True); i = i[u]
        for c in W:
            v = V[c][i]; ok = ~np.isnan(v); a = ok & (yy[i] <= 2024); b = ok & (yy[i] >= 2025)
            if a.sum() < 80 or b.sum() < 80: continue
            va, vb = v[a], v[b]; res.append((vid, ur, "низ" if kr > 0 else "верх", w, *combo, E[c], a.sum(), va.mean(), va.mean() / (va.std() / a.sum() ** .5), b.sum(), vb.mean(), vb.mean() / (vb.std() / b.sum() ** .5), np.mean([cm[sd, q, c] for q in yy[i][b]])))
r = pd.DataFrame(res, columns=["вид", "ур", "край", "вход", *COND, "выход", "n24", "ср24", "t24", "n26", "ср26", "t26", "сл26"]).round(2); print("вариантов", len(r), "| в плюсе 21–24:", (r["ср24"] > 0).mean().round(2), "| 25–26:", (r["ср26"] > 0).mean().round(2), "| связь", r["ср24"].corr(r["ср26"]).round(2))
t = r[r.t24 >= 2]; print("t24≥2:", len(t), "среднее 25–26", t["ср26"].mean().round(2), "t26≥2:", (t.t26 >= 2).sum()); print(r.sort_values("t24", ascending=False).head(25).to_string()); print("обе t≥1.7"); print(r[(r.t24 >= 1.7) & (r.t26 >= 1.7)].sort_values("t26", ascending=False).head(25).to_string())
