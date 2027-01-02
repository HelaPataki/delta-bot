"""Гэп выходных со стопом = доля расстояния до цели (идея Анастасии 1:2, 02.01.2027)."""
import pandas as pd, re
x = pd.read_parquet("results/crypto_gap/all.parquet"); nc = set(re.findall(r"[^\s,]+", open("results/candle15_brk/noncoin.txt").read())); x = x[~x.s.isin(nc) & ~x.s.str.replace("USDT", "").isin(nc)]; x["y"] = pd.to_datetime(x.t, unit="ms").dt.year; x = x[x["полн"] & (x.q7 >= 1e6)]; W = x[(x["дни"] == "utc") & (x.wd == 0)]
def L(q, k):
    c = f"о{k}"; b = q.groupby("t")[c].mean(); s = q[f"ос{k}"]; return f"n{len(q):6d} стоп {s.mean():.0%} цель {(q['закрыт'] & ~s).mean():.0%} плюс {(q[c]>0).mean():.0%} ср {q[c].mean():+.2f} (по неделям {b.mean():+.2f}±{b.std()/max(len(b),1)**.5:.2f})"
for k in (.25, .33, .5, .75, 1, 1.5, 2):
    print("\nстоп = цель ×", k); [print("  ", y, L(W[W.y == y], k)) for y in range(2021, 2027)]; print("   2021-25", L(W[W.y < 2026], k))
print("\n1:2 подробно"); k = .5
for y in (2025, 2026):
    for sd, n in ((1, "лонг"), (-1, "шорт")):
        print(y, n, L(W[(W.y == y) & (W.sd == sd)], k))
        for a, b in ((3, 5), (5, 10), (10, 20), (20, 40), (40, 9999)): print("    ", a, b, L(W[(W.y == y) & (W.sd == sd) & (W.w.abs() >= a) & (W.w.abs() < b)], k))
for a, b in ((3, 5), (5, 10), (10, 20), (20, 40), (40, 9999)):
    for sd, n in ((1, "лонг"), (-1, "шорт")): print("2021-25", n, a, b, L(W[(W.y < 2026) & (W.sd == sd) & (W.w.abs() >= a) & (W.w.abs() < b)], k))
K = x[x["дни"] == "kyiv"]; print("Киев", {y: L(K[K.y == y], k) for y in range(2021, 2027)})
print("контроль дни недели 1:2"); [print(wd, L(x[(x["дни"] == "utc") & (x.wd == wd) & (x.y == 2026)], k), "|", L(x[(x["дни"] == "utc") & (x.wd == wd) & (x.y < 2026)], k)) for wd in range(7)]
