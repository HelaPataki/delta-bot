"""Сводка: сигнал × выход по спискам. Подбор — до 2025, проверка — 2025–26. Ошибка — по неделям."""
import numpy as np, pandas as pd
X = ["с5 п10/10 3д", "с8 п10/10 3д", "с8 п15/15 7д", "с12 п15/12 7д", "с5 т15 1д", "с5 т30 3д", "с8 т25 3д", "с10 3д"]
A = {k: pd.read_csv(f"results/pump_when/{k}.csv.gz") for k in ("base", "rich", "rand")}
for z in A.values(): z["год"] = pd.to_datetime(z.day, unit="ms").dt.year; z["w"] = z.day // (7 * 86400000)
def c(z, x): g = z.groupby("w")[x].mean(); return f"{z[x].mean():+.2f}±{g.std()/max(1,len(g))**.5:.2f}"
def tab(z, nm):
    print(f"\n### {nm}"); o = []
    for s, g in z.groupby("сигнал"): o.append({"сигнал": s, "n": len(g), "макс3д≥25": f"{(g['макс3д']>=25).mean():.0%}", **{x: c(g, x) for x in X}})
    print(pd.DataFrame(o).to_string(index=False))
if __name__ == "__main__":
    for lab, m in (("ПОДБОР 2022–24", lambda z: z["год"] <= 2024), ("ПРОВЕРКА 2025–26", lambda z: z["год"] >= 2025)):
        for N in (3, 10, 30): z = A["base"]; tab(z[m(z) & (z.rk <= N)], f"{lab} · список 41 признак, топ-{N}")
        z = A["rand"]; tab(z[m(z)], f"{lab} · случайные монеты")
    z = A["rich"]
    for N in (3, 10, 30): tab(z[z.rk <= N], f"07.2025–12.2026 · список 59 признаков, топ-{N}")
    z = A["rand"]; tab(z[z.day >= pd.Timestamp("2025-07-01").value // 10**6], "07.2025–12.2026 · случайные")
    print("\nпо годам, топ-10 base / rich")
    for s in ("Р5О3", "Р8О3", "Р8О5", "Р12О3", "ПРО", "в начале дня"):
        for x in ("с8 п10/10 3д", "с8 п15/15 7д", "с12 п15/12 7д", "с5 т30 3д"):
            f = lambda z: " ".join(f"{y%100}:{g[x].mean():+.1f}({len(g)})" for y, g in z[(z["сигнал"] == s) & (z.rk <= 10)].groupby("год")); print(f"{s:12s} {x:14s} base {f(A['base'])} | rich {f(A['rich'])}")
