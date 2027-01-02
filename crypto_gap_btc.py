"""Гэп выходных: шорт выросших монет, если BTC за выходные тоже вырос ≥X% — проверка на 2021–2024 (не участвовали в отборе)."""
import datetime as dt, re, numpy as np, pandas as pd, big_day as G
G.LAST = dt.date(2026, 12, 31); D = 86400000; b = G.kl("BTCUSDT", "1d", G.Hst.months(dt.date(2020, 12, 1), dt.date(2026, 12, 31))).set_index("t").c
x = pd.read_parquet("results/crypto_gap/all.parquet"); nc = set(re.findall(r"[^\s,]+", open("results/candle15_brk/noncoin.txt").read())); x = x[~x.s.isin(nc) & ~x.s.str.replace("USDT", "").isin(nc) & x["полн"] & (x.q7 >= 1e6) & (x["дни"] == "utc")].copy(); x["y"] = pd.to_datetime(x.t, unit="ms").dt.year; x["b"] = x.t.map(lambda t: (b.get(t - D, np.nan) / b.get(t - 3 * D, np.nan) - 1) * 100)
def L(q, c): m = q.groupby("t")[c].mean(); return f"{q[c].mean():+.2f} нед {m.mean():+.2f}±{m.std()/max(len(m),2)**.5:.2f} плюс недель {(m>0).mean():.0%} из {len(m)} (n{len(q)})"
for nm, w in (("понедельник", x.wd == 0), ("остальные дни", x.wd != 0)):
    for X in (1, 1.5, 2, 3, 5):
        for c in ("ст15", "r", "о0.5"):
            q = x[w & (x.sd == -1) & (x.b >= X)]; print(nm, f"BTC≥{X}% {c:5}", "21–24:", L(q[q.y < 2025], c), "|", " ; ".join(f"{y} {L(q[q.y==y], c)}" for y in (2025, 2026)))
q = x[(x.wd == 0) & (x.sd == -1) & (x.b >= 2)]; print("по годам ст15", {y: L(z, "ст15") for y, z in q.groupby("y")})
