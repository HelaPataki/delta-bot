import io, contextlib, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()): exec(open("ta_short_deep.py").read())
G0 = F[dn & (F["ранг оборота"] >= .7)].copy(); print("— соседи —")
for q_ in (.6, .7, .8, .9): yr(f"оборот верх {1 - q_:.0%}", F[dn & (F["ранг оборота"] >= q_)])
yr("верх 30% + BTC ниже MA50", G0[G0["btc50"] < 0]); yr("верх 30% + BTC выше MA50", G0[G0["btc50"] >= 0]); yr("верх 30%, выход A", G0, "A"); yr("верх 30%, выход D", G0, "D"); yr("верх 30%, тренд любой", F[F["ранг оборота"] >= .7]); yr("случайно, верх 30%, тренд вниз", rnd[(rnd["ранг оборота"] >= .7) & (rnd["ниже MA50д"].astype(str) == "True")])
z = G0[G0.y == 2026]; print("по месяцам 2026:", z.groupby(pd.to_datetime(z.t, unit="ms").dt.strftime("%m")).C.agg(["size", "mean"]).round(1).T.to_string()); print("без 1% лучших", G0.C.sort_values()[:-len(G0) // 100].mean().round(2), "стопов", (G0.C < -9.5).mean().round(2), "тейков", (G0.C > 18).mean().round(2))
SF = G0
with contextlib.redirect_stdout(io.StringIO()): exec(open("combo_final_sim.py").read().split("cut = X[")[0])
PR["тa"] = 9
def add(M): return pd.concat([X, pd.DataFrame({"стратегия": "тa", "монета": M.s, "вход": M.t.astype("int64"), "выход": (M.t + M["Cдн"] * 86400000).astype("int64"), "r": M.C + .3})]).reset_index(drop=True)   # +0,3: издержки — ниже 0,5 на сделку
print("— 2026, пропуски 15%, 1000 прогонов: медиана / 5% / худший / просадка —")
V = [("без теханализа (бот сейчас)", None, 1, 9)] + [(f"+ {nm}, вес {w}, до {m} сразу", M, w, m) for nm, M in (("ложный пробой верх 30%", SF[SF.y == 2026]), ("то же, BTC ниже MA50", SF[(SF.y == 2026) & (SF["btc50"] < 0)])) for w, m in ((.25, 2), (.25, 4), (.5, 1), (.5, 2))]
for nm, M, w, m in V:
    K["тa"] = w; MAXS["тa"] = m; Z = X if M is None else add(M); R = [sim(Z, i, .15)[:2] for i in range(1000 if M is None else 400)]; e = np.array(R); print(f"{nm:55s} {np.median(e[:, 0]):7,.0f} {np.percentile(e[:, 0], 5):7,.0f} {e[:, 0].min():6,.0f} {np.median(e[:, 1]):.0f}%")
