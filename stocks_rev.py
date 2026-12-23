"""Акции: откат после сильного дня. Без наложений (акция — раз в 5 торговых дней), комиссия 0,2%, оборот ≥ $5M, лимит 3 новых сделки в день (самые сильные)."""
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(open("stocks_an.py").read())
def run(th, side, h, cap=3, liq=5):
    X = A[(A["оборот $M"] >= liq) & ((A["ход1"] >= th) if side < 0 else (A["ход1"] <= -th)) & A[f"л{h}"].notna()].copy(); last = {}; keep = []
    for i, s, d, n in zip(X.index, X.s, X.d, X["дней"]):
        if n - last.get(s, -99) >= h: keep.append(i); last[s] = n
    X = X.loc[keep]; X["a"] = X["ход1"].abs(); X = X.sort_values(["d", "a"], ascending=[True, False]).groupby("d").head(cap); X["r"] = side * X[f"л{h}"] - C; return X
for side, nm in ((-1, "ШОРТ после роста"), (1, "ЛОНГ после падения")):
    o = []
    for th in (5, 8, 12, 15):
        for h in (1, 3, 5, 10):
            X = run(th, side, h); r = {"порог": th, "дней": h}
            for p in ("до 09", "09–12"):
                x = X[X["пер"] == p]; r[p] = f"{x.r.mean():+.2f}±{se(x.r, x.d):.2f}, мед {x.r.median():+.1f}, +{(x.r > 0).mean():.0%}, n{len(x)}"
            r["без 5 лучших"] = round(X.r.sort_values()[:-5].mean(), 2); r["худшая"] = round(X.r.min(), 1); r["хуже −25%"] = int((X.r < -25).sum()); o.append(r)
    print(nm); print(pd.DataFrame(o).to_markdown(index=False))
for side, th in ((-1, 8), (1, 8), (1, 12), (-1, 12)):
    X = run(th, side, 5); print(side, th, X.groupby(X.d.dt.to_period("M").astype(str)).r.agg(["size", "mean"]).round(1).T.to_string())
