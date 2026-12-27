"""Следы маркетмейкера (вопрос Анастасии 27.12.2026): чем монета за 60 дней до пампа +200…500% отличается от +50…100% и от обычных дней; что в дни пампа и у вершины. Дневные данные, 2025–2026, все фьючерсы с делистнутыми."""
import numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore")
from sklearn.metrics import roc_auc_score as auc
NC = set(open("results/candle15_brk/noncoin.txt").read().split()) | {"BTCUSDT", "ETHUSDT"}; d = pd.read_csv("results/slide26/all.csv.gz"); d = d[~d.s.isin(NC)].sort_values(["s", "t"]); P, V, T = [], [], []
L = lambda x, n, f="mean": getattr(pd.Series(x).rolling(n, min_periods=max(3, n // 2)), f)().to_numpy()
for s, g in d.groupby("s", sort=False):
    if len(g) < 60: continue
    g = g.reset_index(drop=True); o, h, l, c, q, n, tb, sq, fr, oi, oiv, ta, tp, ls, cap = (g[x].to_numpy(float) for x in ("o", "h", "l", "c", "q", "n", "tb", "sq", "f", "oi", "oiv", "ta", "tp", "ls", "cap")); N = len(g); mv = c / o - 1; med = L(q, 30, "median"); ts = q / np.maximum(n, 1); cv = np.nan_to_num((2 * tb - 1) * q); lag = lambda x, k: np.r_[np.full(k, np.nan), x[:-k]]
    F = {}
    for w in (7, 14, 30):
        F[f"цена {w}д %"] = (c / lag(c, w) - 1) * 100; F[f"OI {w}д %"] = (oi / lag(oi, w) - 1) * 100; F[f"чистые покупки {w}д % оборота"] = L(cv, w, "sum") / L(q, w, "sum") * 100; F[f"ширина {w}д %"] = (L(h, w, "max") / L(l, w, "min") - 1) * 100
    F["OI растёт, цена стоит"] = F["OI 14д %"] - F["цена 14д %"]; F["покупки − цена 30д"] = F["чистые покупки 30д % оборота"] - F["цена 30д %"] / 5
    F["к мин 60д %"] = (c / L(l, 60, "min") - 1) * 100; F["к макс 60д %"] = (c / L(h, 60, "max") - 1) * 100; F["объём 7д к 30д"] = L(q, 7) / L(q, 30); F["средняя сделка 7д к 30д"] = L(ts, 7) / L(ts, 30); F["дней поглощения 30д"] = L(((q >= 2.5 * lag(med, 1)) & (np.abs(mv) < .04)).astype(float), 30, "sum"); F["дней с объёмом ×3 30д"] = L((q >= 3 * lag(med, 1)).astype(float), 30, "sum"); F["спот доля 7д"] = L(sq, 7) / L(q, 7); F["спот доля 7д к 30д"] = F["спот доля 7д"] / (L(sq, 30) / L(q, 30)); F["OI/капа %"] = oiv / (cap * 1e6) * 100; F["OI/оборот"] = oiv / L(q, 7); F["топы L/S"] = tp; F["топы Δ14д %"] = (tp / lag(tp, 14) - 1) * 100; F["толпа L/S"] = ls; F["толпа Δ14д %"] = (ls / lag(ls, 14) - 1) * 100; F["топы/толпа"] = tp / ls; F["фандинг 7д"] = L(fr, 7, "sum"); F["капа $M"] = cap; F["оборот $M"] = L(q, 7) / 1e6; F["возраст дн"] = np.arange(N, dtype=float); F["рывков +25% за 90д"] = L((h / o > 1.25).astype(float), 90, "sum")
    X = pd.DataFrame({"s": s, "t": g.t, **F}); X["m14"] = [h[i + 1:i + 15].max() / c[i] - 1 if i + 15 <= N else np.nan for i in range(N)]; X["мин14"] = [l[i + 1:i + 15].min() / c[i] - 1 if i + 15 <= N else np.nan for i in range(N)]; X["ход14"] = [(c[i + 14] / c[i] - 1) * 100 if i + 14 < N else np.nan for i in range(N)]; V.append(X)
    i = 30
    while i < N - 15:
        if l[i] == l[max(0, i - 7):i + 1].min() and h[i + 1:i + 15].max() >= 1.5 * l[i] and l[i] <= l[i + 1:i + 3].min():
            b, pk, j = l[i], i, i + 1
            while j < min(N, i + 45):
                if h[j] > h[pk] or pk == i: pk = j
                if c[j] < b + .5 * (h[pk] - b) and j > pk: break
                j += 1
            g_ = h[pk] / b - 1; P.append({**X.iloc[i - 1].to_dict(), "i": i, "рост": g_, "дней": pk - i, "класс": "50–100%" if g_ < 1 else "100–200%" if g_ < 2 else "200%+"})
            z = pk; base = {k: np.nanmean(v[max(0, i - 14):i]) for k, v in (("q", q), ("oi", oi), ("ls", ls), ("tp", tp), ("ts", ts), ("sd", sq / q))}
            for k in range(-4, 6):
                y = z + k
                if 0 <= y < N: T.append({"ст": g.t[i], "класс": P[-1]["класс"], "к": k, "цена": c[y] / h[pk], "объём ×": q[y] / base["q"], "OI ×": oi[y] / base["oi"], "покупки %": tb[y] * 100, "фандинг": fr[y], "толпа ×": ls[y] / base["ls"], "топы ×": tp[y] / base["tp"], "сделка ×": ts[y] / base["ts"], "спот доля ×": (sq[y] / q[y]) / base["sd"]})
            i = max(j, i + 14)
        else: i += 1
P, V, T = pd.DataFrame(P), pd.concat(V), pd.DataFrame(T); P["y"] = pd.to_datetime(P.t, unit="ms").dt.year; F = [c for c in V if c not in ("s", "t", "m14", "мин14", "ход14")]
print(P.groupby(["класс", "y"]).size().unstack().to_string(), "| ≥500%:", (P["рост"] >= 5).sum(), "| дней до вершины", P.groupby("класс")["дней"].median().to_dict(), "| монет с 200%+", P[P["рост"] >= 2].s.nunique(), "из", d.s.nunique()); C = V[V.m14 < .2].sample(20000, random_state=0)
print("\nЗА ДЕНЬ ДО МИНИМУМА: медианы и AUC (200%+ против 50–100%), отдельно 2025 и 2026"); a, b = P[P["класс"] == "200%+"], P[P["класс"] == "50–100%"]; R = []
for f in F:
    u = [auc(np.r_[np.ones(len(p)), np.zeros(len(r))], np.r_[p, r]) for y in (2025, 2026) for p, r in [(a[a.y == y][f].replace([np.inf, -np.inf], np.nan).dropna(), b[b.y == y][f].replace([np.inf, -np.inf], np.nan).dropna())]]; R.append([f, C[f].median(), b[f].median(), P[P["класс"] == "100–200%"][f].median(), a[f].median(), *u])
R = pd.DataFrame(R, columns=["признак", "обычный", "50–100", "100–200", "200+", "AUC25", "AUC26"]); R["сила"] = np.where((R.AUC25 - .5) * (R.AUC26 - .5) > 0, np.minimum(abs(R.AUC25 - .5), abs(R.AUC26 - .5)), -1); print(R.sort_values("сила", ascending=False).round(3).to_string(index=False))
print("\nДНИ ВОКРУГ ВЕРШИНЫ (медианы, к среднему за 14 дней до старта)"); print(T.groupby(["класс", "к"]).median(numeric_only=True).round(2).to_string())
print("\nВПЕРЁД: каждый день, верхние 10% признака → шанс +50% / +100% / +200% за 14 дней, −30%, средний ход"); V["y"] = pd.to_datetime(V.t, unit="ms").dt.year; V = V.dropna(subset=["m14", "ход14"]); W = [("все", V.s != "")] + [(f"{f} верх", V[f] >= V[V.y == 2025][f].quantile(.9)) for f in F] + [(f"{f} низ", V[f] <= V[V.y == 2025][f].quantile(.1)) for f in F]
flat = (V["к мин 60д %"] < 20) & (V["ширина 14д %"] < 25); W += [("у дна и узко", flat), ("+ OI 14д ≥ +15%", flat & (V["OI 14д %"] >= 15)), ("+ чистые покупки 14д > +1%", flat & (V["чистые покупки 14д % оборота"] > 1)), ("+ OI≥15 и покупки>0", flat & (V["OI 14д %"] >= 15) & (V["чистые покупки 14д % оборота"] > 0)), ("+ дни поглощения ≥2", flat & (V["дней поглощения 30д"] >= 2)), ("+ топы +20%", flat & (V["топы Δ14д %"] >= 20)), ("+ спот доля ×1.3", flat & (V["спот доля 7д к 30д"] >= 1.3)), ("+ крупнее сделки ×1.2", flat & (V["средняя сделка 7д к 30д"] >= 1.2)), ("+ OI≥15 и толпа −15%", flat & (V["OI 14д %"] >= 15) & (V["толпа Δ14д %"] <= -15))]
O = []
for n, w in W:
    r = [n]
    for y in (2025, 2026): x = V[w & (V.y == y)]; r += [len(x), *(round((x.m14 >= k).mean() * 100, 1) for k in (.5, 1, 2)), round((x["мин14"] <= -.3).mean() * 100, 1), round(x["ход14"].mean(), 1)]
    O.append(r)
O = pd.DataFrame(O, columns=["условие"] + [f"{k}·{y}" for y in (25, 26) for k in ("n", "+50", "+100", "+200", "−30", "ход")]); O["мин"] = np.minimum(O["+100·25"] / O["+100·25"][0], O["+100·26"] / O["+100·26"][0]); print(pd.concat([O.iloc[:1], O.iloc[1:-9].sort_values("мин", ascending=False).head(16), O.iloc[-9:]]).round(2).to_string(index=False))
P.to_csv("results/mm_trace.csv", index=False, float_format="%.5g"); print(P.sort_values("рост", ascending=False).head(15)[["s", "t", "рост", "дней"]].assign(t=lambda x: pd.to_datetime(x.t, unit="ms").dt.date).to_string(index=False))
