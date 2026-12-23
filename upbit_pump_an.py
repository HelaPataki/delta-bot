"""Корейский памп → шорт: сводка. Среднее ± ошибка (по дням-кластерам), годы, соседи, выходы, концентрация, слоты."""
import io, contextlib, numpy as np, pandas as pd
v = pd.read_csv("results/upbit_pump/events.csv.gz"); d = pd.to_datetime(v.t, unit="ms"); v["год"] = d.dt.year; v["день"] = v.t // 86400000; v["час"] = d.dt.hour
def c(z, k): g = z.groupby("день")[k].mean(); return f"{z[k].mean():+.1f}±{g.std()/max(1,len(g))**.5:.1f} мед{z[k].median():+.0f} {(z[k]>0).mean():.0%}"
def line(nm, z, k="с30 3д"): print(f"{nm:34s} n={len(z.dropna(subset=[k])):4d} {c(z,k)} | " + " ".join(f"{y%100}:{g[k].mean():+.1f}({len(g)})" for y, g in z.groupby("год")))
if __name__ == "__main__":
    for k in ("с30 1д", "с30 3д", "с30 5д", "с30 7д"):
        print("\n==", k)
        for s in sorted(v["сигнал"].unique()): line(s, v[v["сигнал"] == s], k)
    B = v[v["сигнал"] == "d50 p15 v5"]; print("\n== выходы d50 p15 v5 / d50 p20 v5 / d40 p20 v5: среднее (25–26)")
    for s_ in (15, 20, 30, 40, 0): print(s_, " | ".join("  ".join(f"{hd}д {z[f'с{s_} {hd}д'].mean():+.1f}({z[z['год']>=2025][f'с{s_} {hd}д'].mean():+.1f})" for hd in (1, 2, 3, 5, 7)) for z in (v[v["сигнал"] == x] for x in ("d50 p15 v5", "d50 p20 v5", "d40 p20 v5"))))
    print("\nмонеты", B["монета"].value_counts().head(8).to_dict(), "без 5 лучших", B["с30 3д"].sort_values()[:-5].mean().round(1), "макс в день", B.groupby("день").size().max())
    for nm, q in (("на Upbit ≤30 дн", B["дней на Upbit"] <= 30), (">30 дн", B["дней на Upbit"] > 30), ("у пика (откат <5%)", B["от пика"] > -5), ("откат ≥5%", B["от пика"] <= -5), ("оборот ≥$20M", B.u24 >= 2e7), ("оборот <$20M", B.u24 < 2e7), ("ночь Кореи (15–23 UTC)", B["час"] >= 15), ("день", B["час"] < 15), ("ход72 ≥40", B["ход72"] >= 40), ("ход72 <40", B["ход72"] < 40)): line(nm, B[q])
    r = pd.read_csv("results/upbit_pump/reentry.csv"); r["год"] = pd.to_datetime(r["T"], unit="ms").dt.year; print("\nПЕРЕЗАХОД", len(r))
    for w in (6, 12, 18, 24, 36, 48, 72): print(f"+{w}ч", " | ".join(f"{h}д {r[f'+{w}ч {h}д'].mean():+.1f}±{r[f'+{w}ч {h}д'].std()/len(r)**.5:.1f} (25: {r[r['год']==2025][f'+{w}ч {h}д'].mean():+.1f}, 26: {r[r['год']==2026][f'+{w}ч {h}д'].mean():+.1f})" for h in (3, 5, 7)))
    # слоты
    with contextlib.redirect_stdout(io.StringIO()): exec(open("combo_final_sim.py").read().split("cut = X[")[0])
    XX = {y: pd.read_csv(f"results/combo_final{y}_trades.csv") for y in (2025, 2026)}; PR.update({"кп": 5.5, "ре": 5.5})
    def add(X, z, nm, k): z = z.dropna(subset=[k]); return pd.concat([X, pd.DataFrame({"стратегия": nm, "монета": z["монета"], "вход": z["вх"].astype("int64"), "выход": z[k + " выход"].astype("int64"), "r": z[k]})]).reset_index(drop=True)
    v["вх"] = v.t; print("\nприоритеты", PR); J = {}
    V = [("бот сейчас", [])] + [(f"+{s} {k} вес {w}", [("кп", v[v["сигнал"] == s], k, w)]) for s in ("d50 p15 v5", "d50 p20 v5", "d40 p20 v5") for k in ("с30 3д", "с30 7д") for w in (.5, 1)]
    for w in (18, 24, 36): r[f"вх{w}"] = r["стоп в"] + w * 3600000
    V += [(f"+перезаход +{w}ч 7д вес {q}", [("ре", r.assign(вх=r[f"вх{w}"]), f"+{w}ч 7д", q)]) for w in (18, 24, 36) for q in (.5, 1)]
    V += [("+памп d50 p15 3д ½ + перезаход 24ч 1", [("кп", v[v["сигнал"] == "d50 p15 v5"], "с30 3д", .5), ("ре", r.assign(вх=r["вх24"]), "+24ч 7д", 1)])]
    for nm, L in V:
        o = []
        for y in XX:
            Z = XX[y]
            for s, z, k, w in L: K[s] = w; Z = add(Z, z[z["год"] == y], s, k)
            e = np.array([sim(Z, i, .15)[:2] for i in range(400)]); J.setdefault(y, e[:, 0]); o.append(f"{y}: {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} худ {e[:,0].min():5,.0f} пр {np.median(e[:,1]):.0f}/{np.percentile(e[:,1],95):.0f}% лучше {np.mean(np.random.default_rng(0).permutation(e[:,0])>J[y]):.0%}")
        print(f"{nm:40s} " + " | ".join(o), flush=True)
