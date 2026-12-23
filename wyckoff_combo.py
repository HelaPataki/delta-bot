"""Вайкофф в слотах бота как добавка с низшим приоритетом. 2025 и 2026, −0,5%, пропуски 15%, 400 прогонов."""
import io, contextlib, numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()):
    exec(open("combo_final_sim.py").read().split("cut = X[")[0]); exec(open("wyckoff_years.py").read().split("\nif __name__")[0])
XX = {y: pd.read_csv(f"results/combo_final{y}_trades.csv") for y in (2025, 2026)}; PR["wy"] = 9
def pick(sd, s, f=None): m = (A["напр"] == sd) & (A["сетап"] == s); return uniq(A[m if f is None else m & f])
T1 = pick(-1, "тест выноса"); T2 = pick(-1, "тест выноса", (A.btc50 < 0) & a_); L1 = pick(1, "вынос"); L2 = pick(1, "вынос", (A.btc50 >= 0) & ~ctx)
for nm, z in (("шорт тест выноса", T1), ("  BTC вниз+оборот", T2), ("лонг спринг", L1), ("  BTC вверх, без падения до", L2)): print(nm, "среднее НА СДЕЛКУ, A/E:", z.groupby("y")[["A", "E"]].mean().round(1).T.to_dict("list"), "сделок в год", z.groupby("y").size().to_dict())
def add(X, M, x): return pd.concat([X, pd.DataFrame({"стратегия": "wy", "монета": M.s, "вход": M.t.astype("int64"), "выход": (M.t + M[x + "дн"] * D_).astype("int64"), "r": M[x] + .3})]).reset_index(drop=True)
for nm, M, x, w, m in [("бот сейчас", None, "A", 1, 1)] + [(f"+{nm}, {x}, вес {w} до {m}", M, x, w, m) for nm, M in (("шорт тест", T1), ("шорт тест, BTC вниз+оборот", T2), ("спринг", L1), ("спринг BTC вверх", L2)) for x in "AE" for w, m in ((.25, 2), (.5, 1))]:
    K["wy"] = w; MAXS["wy"] = m; o = []
    for y in (2025, 2026):
        Z = XX[y] if M is None else add(XX[y], M[M.y == y], x); e = np.array([sim(Z, i, .15)[:2] for i in range(300)]); o.append(f"{y}: {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} худ {e[:,0].min():5,.0f} пр {np.median(e[:,1]):.0f}%")
    print(f"{nm:45s} " + " | ".join(o), flush=True)
