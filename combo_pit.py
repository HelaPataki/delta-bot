"""Связка как в бою (новости ≤ 1 слота, остаток ≥ 0,5; −0,5% проскальзывания), но L3 — на ВСЕХ монетах (results/l3_pit): 22.12.2026.
Прежний L3 (l3_hourly) брал только монеты, у которых капа ≥ $10M была в день расчёта (ноябрь 2026), — обвалившиеся в список не попали (ошибка выжившего).
Длительность сделок в l3_pit не сохранена: берётся случайно из прежних сделок L3 с тем же исходом (стоп / тейк), по времени = 7 дней. Акции исключены."""
DOC3 = __doc__
exec(open("combo_newspart.py").read().split('V = [("без')[0])
P = pd.read_csv("results/l3_pit/all.csv.gz"); P = P[(P["режим"] == "как бот") & P["фильтр"] & P["готова"] & ~P["монета"].isin(["SNDKUSDT"])]
P["год"] = pd.to_datetime(P.t, unit="ms").dt.year; rng = np.random.default_rng(1)
L = [DOC3, "", "| год | L3 | сделок L3 | ср. % | медиана $ | худший | просадка | худшая | прополка 15%: медиана |", "|---|---|---|---|---|---|---|---|---|"]
for y in (2025, 2026):
    A = year(y); o = A[A["стратегия"] == "L3"]; T = o["вход"].max(); h = o["выход"] - o["вход"]
    st, tk = h[o.r < -9].to_numpy(), h[o.r > 19].to_numpy(); n = P[(P["год"] == y) & (P.t <= T)]
    ex = [t + (rng.choice(st) if r < -9 else rng.choice(tk) if r > 19 else 168 * H) for t, r in zip(n.t, n.r)]
    N = pd.DataFrame({"стратегия": "L3", "монета": n["монета"], "вход": n.t, "выход": np.array(ex, "int64"), "r": n.r})
    rest = A[A["стратегия"] != "L3"]
    print(rest.groupby("стратегия").r.agg(["size", "mean"]).round(2))
    for nm, X, q in (("прежний", A, o), ("все монеты", pd.concat([rest, N]), N), ("без L3", rest, o[:0])):
        X = X.reset_index(drop=True); R = np.array([sim3(X, s, cap=1, part=.5) for s in range(500)]); D_ = np.array([sim3(X, s, cap=1, part=.5, drop=.15) for s in range(500)])
        L.append(f"| {y} | {nm} | {len(q)} | {q.r.mean() if len(q) else 0:.2f} | {np.median(R[:,0]):,.0f} | {R[:,0].min():,.0f} | {np.median(R[:,1]):.0f}% | {R[:,1].max():.0f}% | {np.median(D_[:,0]):,.0f} |")
open("results/combo_pit_summary.md", "w").write("\n".join(L)); print("\n".join(L))
