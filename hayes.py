"""Посты Артура Хейса: что делали монеты потом (02.01.2027). Даты — из новостей. Вход по открытию следующего дня UTC (час поста часто неизвестен). Сравнение с BTC и с медианой всех альтов."""
import datetime as dt, numpy as np, pandas as pd, big_day as G
G.LAST = dt.date(2026, 12, 31); D = 86400000
# время = первый заголовок СМИ с этой монетой (UTC), 23 ч — час неизвестен (из веб-поиска); повтор той же монеты раньше 7 дней не считаем
B_ = """25-01-04 12 BIO|25-02-03 06 GOAT|25-05-19 08 ETH|25-05-23 06 HYPE|25-07-10 13 ETH|25-07-25 06 ENA|25-08-11 08 ETH|25-08-22 06 ETH|25-08-25 06 HYPE|25-08-28 07 ETHFI ENA|25-09-05 06 BLUR|25-09-11 10 ENA|25-09-13 18 HYPE|25-09-17 15 BIO|25-09-24 22 AAVE|25-10-06 17 ONDO|25-10-16 17 ETH|25-10-26 16 ZEC|25-11-06 09 ZEC|25-11-11 20 UNI|25-11-15 13 ZEC|25-12-26 13 LDO PENDLE|25-12-29 23 ZEC|26-02-09 02 HYPE|26-02-18 23 HYPE|26-03-02 08 HYPE|26-03-09 18 HYPE|26-03-19 07 ETHFI|26-04-08 05 HYPE|26-04-22 08 HYPE|26-05-02 23 ZEC|26-05-14 04 ZEC|26-05-22 23 HYPE ZEC NEAR|26-05-31 23 HYPE|26-06-04 10 WLD|26-06-08 08 HYPE|26-06-15 16 ETH|26-06-29 07 SYN|26-07-16 06 ETH|26-07-17 17 HYPE|26-07-26 13 ETH|26-08-03 20 ENA|26-08-21 13 ENA|26-08-31 06 ETH|26-09-03 16 ENA ETHFI|26-09-06 00 UNI|26-09-15 11 HYPE|26-09-28 06 ETH|26-10-15 23 AERO PENDLE ZAMA|26-11-17 06 ETH ZEC NEAR VVV|26-12-12 11 UNI HYPE ENA ZEC|26-12-23 23 VVV"""
S_ = """25-08-02 07 ETH ENA PEPE|25-09-22 05 HYPE|25-11-16 19 ETH ENA AAVE|26-02-08 13 ENA PENDLE LDO ETHFI|26-06-04 08 HYPE NEAR|26-06-05 07 ZEC|26-06-06 08 WLD|26-06-19 15 ETH|26-08-01 06 ETH|26-10-24 08 ETH ENA UNI"""
H = 3600000; AL = {"PEPE": "1000PEPE"}
def parse(x):
    o = []; last = {}
    for r in x.split("|"):
        a, h, *s = r.split(); t = int(pd.Timestamp("20" + a, tz="UTC").timestamp() * 1000) + (int(h) + 1) * H
        for c in s:
            if t - last.get(c, 0) >= 7 * D: o.append((t, AL.get(c, c))); last[c] = t
    return o
K = {}
def k(s):
    if s not in K: z = G.kl(s + "USDT", "1h", G.Hst.months(dt.date(2024, 12, 1), dt.date(2026, 12, 31))); K[s] = z.set_index("t") if z is not None else None
    return K[s]
p = pd.read_csv("results/slide26/all.csv.gz", usecols=["s", "t", "c", "q"]); p = p[p.q > 1e6]; P = p.pivot_table(index="t", columns="s", values="c")
def alt(t, n): a = P.index.searchsorted(t // D * D) - 1; b = a + n; return ((P.iloc[b] / P.iloc[a] - 1) * 100).median() if b < len(P) else np.nan
def tr(w, e, st, act, cb, sd=1):
    pk = e
    for h, l in zip(w.h, w.l):
        if sd > 0:
            sl = max(e * (1 - st / 100), pk * (1 - cb / 100) if act and pk >= e * (1 + act / 100) else 0)
            if l <= sl: return (sl / e - 1) * 100 - .3
            pk = max(pk, h)
        elif h >= e * (1 + st / 100): return -st - .3
    return sd * (w.c.iloc[-1] / e - 1) * 100 - .3
R = []
for side, L in (("за", parse(B_)), ("продал", parse(S_))):
    for t, s in L:
        z = k(s); b = k("BTC")
        if z is None or t not in z.index: print("нет на фьючерсах", pd.to_datetime(t, unit="ms"), s); continue
        e = z.o[t]; r = {"тип": side, "дата": pd.to_datetime(t, unit="ms").strftime("%y-%m-%d %H"), "монета": s, "сутки до": (e / z.o.get(t - D, np.nan) - 1) * 100}
        for n in (1, 3, 7, 14, 30):
            x = t + n * D - H; ok = x in z.index; r[f"{n}д"] = (z.c[x] / e - 1) * 100 if ok else np.nan; r[f"{n}д-BTC"] = r[f"{n}д"] - (b.c[x] / b.o[t] - 1) * 100 if ok else np.nan; r[f"{n}д-альты"] = r[f"{n}д"] - alt(t, n) if ok else np.nan
        # та же монета в другие дни: среднее за 14 дней по всем часам своего года
        for n in (7, 14): q = z.c.shift(-n * 24) / z.c - 1; u = q[(q.index > t - 90 * D) & (q.index < t + 90 * D)]; r[f"{n}д-сама"] = r[f"{n}д"] - u.mean() * 100
        w = z[(z.index >= t) & (z.index < t + 14 * D)]; r["лонг 15, +20/10"] = tr(w, e, 15, 20, 10); r["лонг 15, +50/10"] = tr(w, e, 15, 50, 10); r["шорт 15 7д"] = tr(w.iloc[:168], e, 15, 0, 0, -1); R.append(r)
X = pd.DataFrame(R).round(1); pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 200); print(X[["тип", "дата", "монета", "сутки до", "1д", "3д", "7д", "14д", "30д", "7д-BTC", "7д-альты", "14д-альты", "лонг 15, +20/10"]].to_string(index=False))
for n, q in X.groupby("тип"):
    q = q.assign(g=q["дата"]); q2 = q.groupby("g").mean(numeric_only=True); print("\n", n, "монет", len(q), "постов", len(q2))
    for c in X.columns[3:]: v, u = q[c].dropna(), q2[c].dropna(); print(f"  {c:16} ср {v.mean():+.1f} мед {v.median():+.1f} плюс {(v>0).sum()}/{len(v)} | по постам {u.mean():+.1f}±{u.std()/len(u)**.5:.1f} | 2025 {q[q.g<'26'][c].mean():+.1f} 2026 {q[q.g>='26'][c].mean():+.1f} | без 3 лучших {v.sort_values()[:-3].mean():+.1f}")
print(X[X["тип"] == "за"].groupby("монета")[["7д", "7д-альты", "14д", "лонг 15, +20/10"]].agg(["mean", "count"]).round(1).to_string()); X.to_csv("results/hayes.csv", index=False)
