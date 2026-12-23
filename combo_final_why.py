import io, contextlib
s = open("combo_final_sim.py").read().split("cut = X[")[0]
with contextlib.redirect_stdout(io.StringIO()): exec(s)
S = pd.read_csv("results/l3_pit/all4y.csv.gz"); S = S[S["режим"] == "как бот"].set_index(["монета", "t"]); F = pd.read_csv("results/audit23/l3_flash.csv").set_index(["монета", "t"])
def var(kind):
    Y = X.copy(); m = Y["стратегия"].isin(["L3", "L3f"]); f = Y["стратегия"] == "L3f"
    for i in Y.index[m]:
        k = (Y.at[i, "монета"], int(Y.at[i, "вход"]))
        if kind == "тейк 20 везде" and f[i]: Y.at[i, "r"] = F.loc[k, "т20"]; Y.at[i, "выход"] = S.loc[k, "выход"]
        if kind == "старое (т20 без фандинга)": Y.at[i, "r"] = S.loc[k, "r"]; Y.at[i, "выход"] = S.loc[k, "выход"]
        if kind == "т30, слот как при т20" and f[i]: Y.at[i, "выход"] = S.loc[k, "выход"]
    return Y
V = {"сейчас: ⚡ тейк 30": X, "т30, слот как при т20": var("т30, слот как при т20"), "⚡ тейк 20": var("тейк 20 везде"), "старое (т20 без фандинга)": var("старое (т20 без фандинга)"), "без ⚡": X[X["стратегия"] != "L3f"], "без L3 вообще": X[~X["стратегия"].isin(["L3", "L3f"])]}
def go(nm, Y):
    a = np.array([sim(Y, i)[0] for i in range(300)]); b = np.array([sim(Y, i, .15)[:2] for i in range(1000)]); print(f"{nm:45s} все: {np.median(a):7,.0f} / {a.min():6,.0f} | пропуски: {np.median(b[:,0]):7,.0f} 5% {np.percentile(b[:,0],5):6,.0f} худш {b[:,0].min():6,.0f} просадка {np.median(b[:,1]):.0f}%")
for nm, Y in V.items(): go(nm, Y)
K["L3f"] = .5; go("⚡ тейк 30, полслота", X); go("⚡ тейк 20, полслота", V["⚡ тейк 20"]); PR["L3f"] = 3.4; go("⚡ тейк 30, полслота, после прочих", X); go("⚡ тейк 20, полслота, после прочих", V["⚡ тейк 20"]); K["L3f"] = 1.; go("⚡ тейк 30, целый, после прочих", X); go("⚡ тейк 20, целый, после прочих", V["⚡ тейк 20"])
# тот же вопрос на всех годах
F = F.reset_index(); F["y"] = pd.to_datetime(F.t, unit="ms").dt.year; g = F[F["вспышек"] >= 3]; print(g.groupby("y")[["т20", "т30"]].agg(["size", "mean"]).round(2)); d = g["т30"] - g["т20"]; print("разница т30−т20", d.mean().round(2), "±", (d.std() / len(d) ** .5).round(2), "2025", d[g.y == 2025].mean().round(2), "2026", d[g.y == 2026].mean().round(2))
