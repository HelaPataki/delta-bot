"""Сводка трёх проверок Upbit."""
import numpy as np, pandas as pd
O = "results/upbit_more/"
def c(x): x = x.dropna(); return f"{x.mean():+.1f}±{x.std()/max(1,len(x))**.5:.1f} мед {x.median():+.1f} ({(x>0).mean():.0%}, {len(x)})" if len(x) else "—"
r = pd.read_csv(O + "reentry.csv"); r["год"] = pd.to_datetime(r["T"], unit="ms").dt.year
print("ПЕРЕЗАХОД: листингов", len(r), "первый шорт", c(r["первый"]), "| выбило", int(r["выбило"].sum()), r[r["выбило"]].groupby("год").size().to_dict()); s = r[r["выбило"]]; print("часов до стопа", s["часов до стопа"].describe().round(0).to_dict())
for k in [x for x in r.columns if x.endswith(("3д", "7д")) and x != "без стопа 7д"]: print(f"{k:28s} все {c(s[k])} | " + " | ".join(f"{y}: {c(g[k])}" for y, g in s.groupby("год")))
p = pd.read_csv(O + "pairs.csv"); p["год"] = pd.to_datetime(p["T"], unit="ms").dt.year; print("\nПАРЫ BTC/USDT:", len(p), p.groupby(["рынок", "год"]).size().to_dict(), "памп мед", round(p["памп"].median(), 1), "среднее", round(p["памп"].mean(), 1))
for k in [x for x in p.columns if x.startswith("+")]: print(f"{k:10s} все {c(p[k])} | " + " | ".join(f"{y}: {c(g[k])}" for y, g in p.groupby("год")))
for nm, q in (("памп ≥10%", p[p["памп"] >= 10]), ("памп <10%", p[p["памп"] < 10])): print(nm, {k: c(q[k]) for k in ("+1ч 3д", "+1ч 7д")})
v = pd.read_csv(O + "volume.csv.gz"); v["год"] = pd.to_datetime(v.t, unit="ms").dt.year; v["w"] = v.t // (7 * 86400000)
C = [x for x in v.columns if x.startswith(("шорт", "лонг"))]; B = v[v["сигнал"] == "случайно"].groupby("w")[C].mean().rolling(3, center=True, min_periods=1).mean()
for k in C: v[k + "+"] = v[k] - v.w.map(B[k])
print("\nОБЪЁМ. монет", v["монета"].nunique())
def tab(v, nm): print("\n" + nm); print(pd.DataFrame([{"сигнал": a, "n": len(g), "ход24 до": round(g["ход24"].median(), 1), **{k: f"{g[k].mean():+.1f}/{g[k+'+'].mean():+.1f}±{g[k+'+'].std()/len(g)**.5:.1f}" for k in C}} for a, g in v.groupby("сигнал")]).to_string(index=False))
tab(v, "ВСЕ (сделка / сверх случайного ± ошибка)"); tab(v[v["ход24"] >= 15], "ПОСЛЕ РОСТА ≥15% ЗА СУТКИ"); tab(v[v["ход24"] >= 40], "ПОСЛЕ РОСТА ≥40%"); tab(v[v["ход24"] < 5], "БЕЗ РОСТА (<5%)")
for k in ("шорт 24ч", "шорт 72ч", "шорт 168ч", "лонг 24ч"):
    print("\nпо годам", k)
    for a, g in v.groupby("сигнал"): print(f"{a:34s} " + " | ".join(f"{y}: {z[k].mean():+.1f}/{z[k+'+'].mean():+.1f} ({len(z)})" for y, z in g.groupby("год")))
