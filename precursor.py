"""Предвестники пампа, которых ещё не проверяли (27.12.2026). Дневные данные 2025–26 всех фьючерсов, без акций. ГИПОТЕЗЫ ДО ЗАПУСКА:
 А) заразность: сколько монет дали +25% за день (high/open) за последние 1/3/7 дней → шанс пампа у остальных;
 Б) «семья»: 5 монет с самой похожей собственной (за вычетом рынка) доходностью за 90 дней; сосед дал ≥+30% за 1–3 дня, эта монета ещё нет (|ход 3д|<10%);
 В) собственная история: дней с последнего рывка ≥25% (3–7, 8–14, 15–30, 31–60, 61–120, никогда за 120) при тишине сейчас;
 Г) набор позиций при стоящей цене: OI +15/30/50% за 1/3/7 дней, |цена| <5%; с толпой в шортах / лонгах, с покупками;
 Д) день недели и число месяца;  Е) пробный укол: день с фитилём вверх ≥10% (high/close) и объёмом ≥×3, закрытие почти там же;
 Ж) резкий рост средней сделки ≥×1,5 при тихой цене;  З) спот просыпается раньше фьючерса: доля спота ×2;  И) фандинг мигнул.
Метрики: +50% и +100% за 7 дней (high), −20% за 7 дней, лонг стоп 15 / после +20% откат 10 / 14 дней, −0,3%, фандинг. Сравнение с «все дни» того же года; ± по неделям."""
import warnings, numpy as np, pandas as pd; warnings.filterwarnings("ignore")
src = open("smooth_pump.py").read(); exec(src[src.index("def tr("):src.index("def build(")]); NC = set(open("results/candle15_brk/noncoin.txt").read().split()) | {"BTCUSDT", "ETHUSDT"}
d = pd.read_csv("results/slide26/all.csv.gz"); d = d[~d.s.isin(NC)].sort_values(["s", "t"]).reset_index(drop=True); g = d.groupby("s", sort=False)
d["r"] = g.c.pct_change(); mk = d.groupby("t").r.median(); d["x"] = d.r - d.t.map(mk); d["spk"] = (d.h / d.o - 1).clip(upper=20); d["med"] = g.q.transform(lambda q: q.rolling(20).median().shift(1)); d["vx"] = d.q / d.med; d["ts"] = d.q / d.n; d["i"] = g.cumcount()
for k in (1, 3, 7): d[f"m{k}"] = g.c.pct_change(k); d[f"oi{k}"] = g.oi.pct_change(k)
d["ts7"] = d.ts / g.ts.transform(lambda v: v.rolling(30, min_periods=15).mean().shift(1)); d["sp"] = d.sq / d.q; d["sp30"] = d.sp / g.sp.transform(lambda v: v.rolling(30, min_periods=15).mean().shift(1)); cv = (2 * d.tb - 1) * d.q; d["b7"] = cv.groupby(d.s).transform(lambda v: v.rolling(7).sum()) / g.q.transform(lambda v: v.rolling(7).sum()) * 100
n25 = d[d.spk >= .25].groupby("t").size().reindex(sorted(d.t.unique()), fill_value=0) / d.groupby("t").size(); 
for k in (1, 3, 7): d[f"зар{k}"] = d.t.map(n25.rolling(k).mean() * 100)
W = d.pivot(index="t", columns="s", values="x"); R3 = d.pivot(index="t", columns="s", values="m3"); T_ = list(W.index); fam = {}
for a in range(90, len(T_), 7):                                              # соседи пересчитываем раз в неделю, только по прошлому
    w = W.iloc[a - 90:a]; w = w.loc[:, w.notna().sum() >= 80].clip(-.3, .3); C = np.corrcoef(w.fillna(0).to_numpy().T); np.fill_diagonal(C, -1); top = np.argsort(-C, 1)[:, :5]; nm = w.columns.to_numpy(); r3 = R3[nm].to_numpy()[a - 0:a + 7] if a + 0 < len(T_) else None
    for b in range(a, min(a + 7, len(T_))):
        v = R3[nm].iloc[b].to_numpy(); q = np.nanmax(np.where(np.isnan(v[top]), -9, v[top]), 1); fam[T_[b]] = pd.Series(q, nm); 
        if b == a: cc = pd.Series(C[np.arange(len(nm)), top[:, 0]], nm)
        fam[(T_[b], "c")] = cc
F = pd.concat({t: v for t, v in fam.items() if not isinstance(t, tuple)}).rename("сосед"); G = pd.concat({t[0]: v for t, v in fam.items() if isinstance(t, tuple)}).rename("близость"); d = d.join(F, on=["t", "s"]).join(G, on=["t", "s"])
o_ = []
for s, z in d.groupby("s", sort=False):
    o, h, l, c = (z[k].to_numpy(float) for k in "ohlc"); f = np.nan_to_num(z.f.to_numpy(float)); N = len(z); sp = z.spk.to_numpy(); last = np.full(N, 999.); p = -999
    A = np.full((N, 4), np.nan)
    for i in range(N):
        last[i] = i - p if p >= 0 else (999 if i >= 120 else np.nan)
        if sp[i] >= .25: p = i; last[i] = 0
        if i + 8 < N and i >= 30: e = o[i + 1]; A[i] = h[i + 1:i + 8].max() / e - 1, l[i + 1:i + 8].min() / e - 1, tr(o, h, l, c, f, i, 20, 10, 14)[0], 0
    o_.append(pd.DataFrame({"last": last, "up": A[:, 0], "dn": A[:, 1], "tr": A[:, 2]}, index=z.index))
d = d.join(pd.concat(o_)); d["y"] = pd.to_datetime(d.t, unit="ms").dt.year; d["dow"] = pd.to_datetime(d.t, unit="ms").dt.dayofweek; d = d[(d.y >= 2025) & d.tr.notna() & (d.q >= 1e6)]
qt = d.m3.abs() < .1; fl = lambda k: d[f"m{k}"].abs() < .05; H = {"ВСЕ ДНИ": d.y > 0}
for k in (1, 3, 7): a = d[d.y == 2025][f"зар{k}"].quantile([.2, .8, .95]).to_numpy(); H.update({f"А рывков за {k}д мало": d[f"зар{k}"] <= a[0], f"А рывков за {k}д много": d[f"зар{k}"] >= a[1], f"А рывков за {k}д очень": d[f"зар{k}"] >= a[2]})
for a in (.3, .5, 1.): H[f"Б сосед +{a:.0%}, сама тихо"] = (d["сосед"] >= a) & qt; H[f"Б то же, близость≥0.4"] = H.get("Б то же, близость≥0.4", d.y < 0) if a > .3 else (d["сосед"] >= a) & qt & (d["близость"] >= .4)
H["Б сосед +30%, близость≥0.6"] = (d["сосед"] >= .3) & qt & (d["близость"] >= .6); H["Б соседи тихо (контроль)"] = (d["сосед"] < .1) & qt
for a, b in ((3, 7), (8, 14), (15, 30), (31, 60), (61, 120)): H[f"В рывок {a}–{b} дн назад, тихо"] = d["last"].between(a, b) & qt
H["В рывков не было 120 дн"] = (d["last"] >= 121) & qt
for k in (1, 3, 7):
    for a in (.15, .3, .5): w = (d[f"oi{k}"] >= a) & fl(k); H[f"Г OI +{a:.0%} за {k}д, цена стоит"] = w; H[f"Г … и L/S<1"] = w & (d.ls < 1) if (k, a) == (3, .15) else H.get("Г … и L/S<1", w)
w = (d.oi3 >= .15) & fl(3); H.update({"Г OI+15% 3д, L/S<0.7": w & (d.ls < .7), "Г OI+15% 3д, L/S>2": w & (d.ls > 2), "Г OI+15% 3д, покупки 7д >0": w & (d.b7 > 0), "Г OI+15% 3д, рывок ≤60 дн": w & d["last"].between(3, 60), "Г OI−15% 3д, цена стоит": (d.oi3 <= -.15) & fl(3)})
for k, n in enumerate("пн вт ср чт пт сб вс".split()): H[f"Д закрылся {n}"] = d.dow == k
H.update({"Е укол ≥10%, ×3": (d.h / d.c >= 1.1) & (d.m1.abs() < .05) & (d.vx >= 3), "Е укол ≥20%, ×3": (d.h / d.c >= 1.2) & (d.m1.abs() < .08) & (d.vx >= 3), "Ж сделка ×1.5, тихо": (d.ts7 >= 1.5) & fl(1), "Ж сделка ×2, тихо": (d.ts7 >= 2) & fl(1), "З спот ×2, тихо": (d.sp30 >= 2) & fl(1), "З спот ×3, тихо": (d.sp30 >= 3) & fl(1), "И фандинг день ≥0.1%, тихо": (d.f >= .1) & fl(1), "И фандинг день ≤−0.3%, тихо": (d.f <= -.3) & fl(1), "И фандинг день ≤−1%, тихо": (d.f <= -1) & fl(1)})
print(f"{'':32}  2025: n | +50% | +100% | −20% | сделка        2026: …")
for n, w in H.items():
    o = []
    for y in (2025, 2026):
        z = d[w & (d.y == y)]
        if len(z) < 40: o.append(f"— ({len(z)})"); continue
        u = (z.tr - z.tr.mean()).groupby(z.t // (7 * 864 * 10**5)).sum(); o.append(f"{len(z):6d} {(z.up>=.5).mean():5.1%} {(z.up>=1).mean():5.1%} {(z.dn<=-.2).mean():4.0%} {z.tr.mean():+5.2f}±{(u**2).sum()**.5/len(z):.2f}")
    print(f"{n:32}", "  |  ".join(o))
