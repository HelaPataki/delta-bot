"""Посты Артура Хейса: что делали монеты потом (02.01.2027). Даты — из новостей. Вход по открытию следующего дня UTC (час поста часто неизвестен). Сравнение с BTC и с медианой всех альтов."""
import datetime as dt, numpy as np, pandas as pd, big_day as G
G.LAST = dt.date(2026, 12, 31); D = 86400000
BUY = [("2025-08-25", "HYPE"), ("2025-10-26", "ZEC"), ("2025-10-30", "ZEC"), ("2025-11-07", "ZEC"), ("2025-11-15", "ZEC"), ("2026-02-09", "HYPE"), ("2026-02-18", "HYPE"), ("2026-04-07", "HYPE"), ("2026-05-22", "HYPE ZEC NEAR"), ("2026-06-01", "HYPE"), ("2026-09-03", "ETH ENA ETHFI"), ("2026-11-17", "ETH ZEC NEAR VVV"), ("2026-12-11", "UNI HYPE ENA ZEC"), ("2026-12-23", "VVV")]
SELL = [("2025-09-21", "HYPE"), ("2026-06-04", "HYPE NEAR"), ("2026-06-05", "ZEC"), ("2026-06-06", "WLD"), ("2026-10-24", "ETH ENA UNI")]
K = {}
def k(s):
    if s not in K: z = G.kl(s + "USDT", "1h", G.Hst.months(dt.date(2025, 8, 1), dt.date(2026, 12, 31))); K[s] = z.set_index("t") if z is not None else None
    return K[s]
p = pd.read_csv("results/slide26/all.csv.gz", usecols=["s", "t", "o", "c", "q"]); p = p[p.q > 1e6]; P = p.pivot_table(index="t", columns="s", values="c")
def alt(t, n): a, b = P.index.searchsorted(t) - 1, P.index.searchsorted(t + n * D) - 1; return ((P.iloc[b] / P.iloc[a] - 1) * 100).median() if t + n * D <= P.index[-1] + D else np.nan
R = []
for side, L in (("за", BUY), ("продал", SELL)):
    for d, ss in L:
        t0 = int(pd.Timestamp(d, tz="UTC").timestamp() * 1000); t = t0 + D
        for s in ss.split():
            z = k(s); b = k("BTC")
            if z is None or t not in z.index: print("нет", d, s); continue
            e = z.o[t]; be = b.o[t]; r = {"тип": side, "дата": d, "монета": s, "день поста": (e / z.o[t0] - 1) * 100}
            for n in (1, 3, 7, 14, 30):
                x = t + n * D - 3600000; ok = x in z.index; r[f"{n}д"] = (z.c[x] / e - 1) * 100 if ok else np.nan; r[f"{n}д-BTC"] = r[f"{n}д"] - (b.c[x] / be - 1) * 100 if ok else np.nan; r[f"{n}д-альты"] = r[f"{n}д"] - alt(t, n) if ok else np.nan
            w = z[(z.index >= t) & (z.index < t + 14 * D)]; r["макс14"] = (w.h.max() / e - 1) * 100; r["мин14"] = (w.l.min() / e - 1) * 100
            pk = e; y = None
            for h, l, c in zip(w.h, w.l, w.c):
                sl = max(e * .85, pk * .9 if pk >= e * 1.2 else 0)
                if l <= sl: y = (sl / e - 1) * 100; break
                pk = max(pk, h)
            r["сделка"] = (y if y is not None else (w.c.iloc[-1] / e - 1) * 100) - .2; R.append(r)
X = pd.DataFrame(R).round(1); pd.set_option("display.width", 250, "display.max_columns", 40); print(X[["тип", "дата", "монета", "день поста", "1д", "3д", "7д", "14д", "30д", "7д-BTC", "7д-альты", "14д-BTC", "14д-альты", "30д-альты", "макс14", "мин14", "сделка"]].to_string(index=False))
for n, q in X.groupby("тип"):
    print("\n", n, len(q)); q2 = q.groupby("дата").mean(numeric_only=True)
    for c in ("день поста", "1д", "3д", "7д", "14д", "30д", "7д-BTC", "14д-BTC", "30д-BTC", "7д-альты", "14д-альты", "30д-альты", "сделка"): print(f"  {c:10} ср {q[c].mean():+.1f} мед {q[c].median():+.1f} плюс {(q[c]>0).sum()}/{q[c].notna().sum()} | по постам {q2[c].mean():+.1f}±{q2[c].std()/q2[c].notna().sum()**.5:.1f} ({(q2[c]>0).sum()}/{q2[c].notna().sum()}) | без ZEC осени 25: {q[~((q['монета']=='ZEC')&(q['дата']<'2026'))][c].mean():+.1f}")
X.to_csv("results/hayes.csv", index=False)
