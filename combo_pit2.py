"""Связка как в бою (новости ≤ 1 слота, остаток ≥ 0,5; −0,5% на сделку) с честными L3 и дельта-лонгом: все монеты архива, капа = монет в обращении × цена тогда. 23.12.2026.
L3: results/l3_pit/all4y (точное время выхода). Дельта-лонг: results/delta_pit, лимит через 2 мин, трейлинг 17,2/12,9, фандинг учтён, капа $10–400M; монеты с неизвестной капой не взяты."""
DOC3 = __doc__
exec(open("combo_newspart.py").read().split('V = [("без')[0])
P = pd.read_csv("results/l3_pit/all4y.csv.gz"); P = P[(P["режим"] == "как бот") & P["фильтр"] & P["готова"]]
G = pd.read_csv("results/delta_pit/all.csv.gz"); G = G[(G["задержка"] == 2) & G["готова"] & G["капа $M"].between(10, 400)]
for d in (P, G): d["год"] = pd.to_datetime(d.t, unit="ms").dt.year
L = [DOC3, "", "| год | вариант | L3 шт / ср. % | дельта шт / ср. % | медиана $ | худший | просадка | худшая | прополка 15%: медиана |", "|---|---|---|---|---|---|---|---|---|"]
for y in (2025, 2026):
    A = year(y); T = A.loc[A["стратегия"] == "L3", "вход"].max(); n, g = P[(P["год"] == y) & (P.t <= T)], G[(G["год"] == y) & (G.t <= T)]
    N = pd.DataFrame({"стратегия": "L3", "монета": n["монета"], "вход": n.t, "выход": n["выход"], "r": n.r}); Q = pd.DataFrame({"стратегия": "лонг", "монета": g["монета"], "вход": g["вход"], "выход": g["трейл выход"], "r": g["трейл"]})
    b3, bd = A[A["стратегия"] == "L3"], A[A["стратегия"] == "лонг"]; R0 = A[~A["стратегия"].isin(["L3", "лонг"])]; e = N[:0]
    for nm, a, b in (("прежний", b3, bd), ("честный", N, Q), ("честный без дельты", N, e), ("честный без L3", e, Q)):
        X = pd.concat([d for d in (R0, a, b) if len(d)]).reset_index(drop=True); R = np.array([sim3(X, s, cap=1, part=.5) for s in range(500)]); D_ = np.array([sim3(X, s, cap=1, part=.5, drop=.15) for s in range(500)])
        L.append(f"| {y} | {nm} | {len(a)} / {a.r.mean() if len(a) else 0:.2f} | {len(b)} / {b.r.mean() if len(b) else 0:.2f} | {np.median(R[:,0]):,.0f} | {R[:,0].min():,.0f} | {np.median(R[:,1]):.0f}% | {R[:,1].max():.0f}% | {np.median(D_[:,0]):,.0f} |")
open("results/combo_pit2_summary.md", "w").write("\n".join(L)); print("\n".join(L))
