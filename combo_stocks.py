"""ПОПРАВКИ 23.12: Upbit — пропуск выплаты даёт +0,06%, а не всю ставку; листинг и разблокировка — с фандингом.
Связка как в бою (новости ≤ 1 слота, остаток ≥ 0,5; −0,5% на сделку) с честными L3 и дельта-лонгом: все монеты архива, капа = монет в обращении × цена тогда. 23.12.2026.
L3: results/l3_pit/all4y (точное время выхода). Дельта-лонг: results/delta_pit, лимит через 2 мин, трейлинг 17,2/12,9, фандинг учтён, капа $10–400M; монеты с неизвестной капой не взяты."""
DOC3 = __doc__
exec(open("combo_newspart.py").read().split('V = [("без')[0])
P = pd.read_csv("results/l3_pit/all4y.csv.gz"); P = P[(P["режим"] == "как бот") & P["фильтр"] & P["готова"]]
G = pd.read_csv("results/delta_pit/all.csv.gz"); G = G[(G["задержка"] == 2) & G["готова"] & G["капа $M"].between(10, 400)]
for d in (P, G): d["год"] = pd.to_datetime(d.t, unit="ms").dt.year
L = [DOC3, "", "| год | вариант | медиана $ | худший | просадка | худшая | прополка: медиана | прополка 5% | прополка просадка |", "|---|---|---|---|---|---|---|---|---|"]
for y in (2025, 2026):
    A = year(y); T = A.loc[A["стратегия"] == "L3", "вход"].max(); n, g = P[(P["год"] == y) & (P.t <= T)], G[(G["год"] == y) & (G.t <= T)]
    N = pd.DataFrame({"стратегия": "L3", "монета": n["монета"], "вход": n.t, "выход": n["выход"], "r": n.r}); Q = pd.DataFrame({"стратегия": "лонг", "монета": g["монета"], "вход": g["вход"], "выход": g["трейл выход"], "r": g["трейл"]})
    b3, bd = A[A["стратегия"] == "L3"], A[A["стратегия"] == "лонг"]; R0 = A[~A["стратегия"].isin(["L3", "лонг"])]; e = N[:0]
    f_ = pd.read_csv("results/upbit_listing/upbit_funding_payments.csv.gz"); f_ = f_[f_["ставка %"] <= -.3].groupby(["монета", "вход"]).size()
    g_ = pd.read_csv("results/upbit_listing/upbit_grid.csv.gz").set_index(["монета", "вход"])["с30 т0 7д"]
    c_ = pd.read_csv("results/cycle_trades/trades.csv.gz")
    c_ = pd.concat([c_[(c_["стратегия"] == "листинг") & (c_["время"] == "час листинга") & (c_["тейк"] == 15) & c_["безубыток"]], c_[(c_["стратегия"] == "разблокировка") & (c_["время"] == "00 UTC") & (c_["тейк"] == 10)]])
    c_ = {(a, b, int(t) // MIN * MIN): r for a, b, t, r in zip(c_["стратегия"], c_["symbol"], c_.t, c_.r)}
    def fix(v):
        k = (v["монета"], v["вход"])
        if v["стратегия"] == "upbit": return g_[k] + .06 * f_.get(k, 0)
        return c_.get((v["стратегия"], *k), v["r"])
    before = R0.groupby("стратегия").r.mean(); R0 = R0.assign(r=[fix(v) for v in R0.to_dict("records")])
    print(y, pd.DataFrame({"шт": R0.groupby("стратегия").size(), "было": before, "стало": R0.groupby("стратегия").r.mean()}).round(2))
    X = pd.concat([R0, N, Q]).reset_index(drop=True)
    fl = pd.read_csv("results/audit23/l3_flash.csv"); fl = {(a, int(b)) for a, b, c in zip(fl["монета"], fl.t, fl["вспышек"]) if c >= 3}
    X["стратегия"] = ["L3f" if a == "L3" and (b, int(c)) in fl else a for a, b, c in zip(X["стратегия"], X["монета"], X["вход"])]
    uk = pd.read_csv("results/audit23/unlock_known.csv"); uk = {(a, int(b) // MIN * MIN) for a, b, c in zip(uk.symbol, uk.t, uk["вид"]) if c == "дата совпала"}
    known = [a != "разблокировка" or (b, int(c)) in uk for a, b, c in zip(X["стратегия"], X["монета"], X["вход"])]
    PR["L3f"] = 0; PR["L3"] = 3.5                                        # как в бою: L3 с молнией первым, обычный — после дельта-лонга
    if y == 2025: continue
    import stocks_short_an as SA
    PR["акции"] = 4.5; VAR = [("без акций (бот сейчас)", None, 1, 9)]
    for th, hd, st in ((12, 5, 30), (12, 5, 25), (15, 5, 30)):
        for sz in (.25, .5, 1.): VAR.append((f"взлёт ≥{th}%, {hd}д, стоп {st}, вес {sz:g}, до {max(1, round(1 / sz))} сразу", (th, hd, st), sz, max(1, round(1 / sz))))
    VAR += [("≥12%, 5д, стоп 30, вес 0.5, до 2, худшие −2% к каждой", (12, 5, 30), .5, 2)]
    for nm, v, sz, mx in VAR:
        Z = X
        if v:
            q = SA.pick(v[0], v[1]); c_ = f"{v[1]}д с{v[2]}"; q = q[q[c_].notna()]
            Z = pd.concat([X, pd.DataFrame({"стратегия": "акции", "монета": q.s, "вход": q.t, "выход": q[c_ + " выход"], "r": q[c_] - (2 if "−2%" in nm else 0)})]).reset_index(drop=True); Z = Z[Z["вход"] <= X["вход"].max()]
        MAXS["акции"] = mx; z = {"L3f": 1, "L3": .5, "акции": sz}
        R = np.array([sim3(Z, s, cap=1, part=.5, size=z) for s in range(500)]); D_ = np.array([sim3(Z, s, cap=1, part=.5, drop=.15, size=z) for s in range(500)])
        L.append(f"| {y} | {nm} | {np.median(R[:,0]):,.0f} | {R[:,0].min():,.0f} | {np.median(R[:,1]):.0f}% | {R[:,1].max():.0f}% | {np.median(D_[:,0]):,.0f} | {np.percentile(D_[:,0],5):,.0f} | {np.median(D_[:,1]):.0f}% |")
open("results/combo_stocks_summary.md", "w").write("\n".join(L)); print("\n".join(L))
