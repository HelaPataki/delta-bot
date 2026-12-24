"""Разбор results/big_day/all.parquet: по годам, против случайных входов в те же дни; одна сделка на сигнал (первое подходящее событие)."""
import numpy as np, pandas as pd, history as Hst, pump_life as PL
from concurrent.futures import ThreadPoolExecutor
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


print("ТОЛПА: первый день, закрывшийся за телом; L/S всех счетов на закрытии этого дня и на закрытии сигнальной свечи")
q = x[(x["вид"] == "день") & (x["ур"] == "тело") & (~x["внутри"].astype(bool)) & (x.x >= 8)]; f = first(q[q["вход"] == "против"])[["s", "t0", "t"]]; m = q.merge(f, on=["s", "t0", "t"])
def met(a):
    s_, t = a; d = pd.to_datetime(t - 1, unit="ms")
    try: z = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/metrics/{s_}/{s_}-metrics-{d:%Y-%m-%d}.zip")
    except Exception: return a, (np.nan,) * 3  # noqa: BLE001
    if z is None: return a, (np.nan,) * 3
    z.columns = z.iloc[0]; z = z[1:].sort_values("create_time"); g = lambda c: float(pd.to_numeric(z[c], errors="coerce").dropna().iloc[-1]) if pd.to_numeric(z[c], errors="coerce").notna().any() else np.nan
    return a, (g("count_long_short_ratio"), g("count_toptrader_long_short_ratio"), g("sum_open_interest"))
K = sorted(set(zip(f.s, f.t)) | set(zip(f.s, f.t0)))
with ThreadPoolExecutor(24) as ex: M = dict(ex.map(met, K))
for n, i in (("ls", 0), ("top", 1), ("oi", 2)): m[n] = [M[a, int(b)][i] for a, b in zip(m.s, m.t)]; m[n + "0"] = [M[a, int(b)][i] for a, b in zip(m.s, m.t0)]
m["dls"] = m.ls / m.ls0 - 1; m["doi"] = m.oi / m.oi0 - 1; m = m[m.ls > 0]; print("событий с данными толпы", len(m) // 2)

import os
cols = ["s", "t0", "t", "x", "сиг$M", "зел", "тело%", "размах%", "повтор", "край", "вход", "напр", "день", "№", "об день", "ls0", "ls", "top", "doi", "y"] + [c for c in m if "т" in c and c.endswith("д") and c[0] in "св" and "с" in c]
os.makedirs("results/big_day", exist_ok=True); m[cols].to_csv("results/big_day/body_events.csv.gz", index=False, float_format="%.4g"); print(len(m), os.path.getsize("results/big_day/body_events.csv.gz"))
