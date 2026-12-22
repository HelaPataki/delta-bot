"""Сложный процент 2025 и 2026 — связка КАК В БОЮ НА 22.12.2026.
Отличия от combo_now.py: шорта фандинг+OI нет (на бумаге); новости — 1/16 депозита, фильтр оборота ≥ $10M, фандинг «просто держим»;
делистинг — фандинг «просто держим»; L3 — с боевым фильтром топ-трейдеров (L/S < 0,7 или taker > 1,4), которого в combo_now НЕ БЫЛО.
$100, ×2, резерв $10, слоты по весу, 500 порядков одновременных сигналов. Проскальзывание: 0 и 0,5% на сделку дополнительно."""
import re
DOC = __doc__
import numpy as np, pandas as pd
base = open("combo_all2026.py").read().split('if __name__ == "__main__":')[0]
exec(base)
K = {"новости": 0.25, "делистинг": 0.5}
TT = pd.read_csv("results/top_traders/top_traders_all.csv.gz"); TT = TT[TT["стратегия"] == "L3"]
NF = pd.read_csv("results/news_filter/trades.csv")
FD = pd.read_csv("results/news_hist/funding_news_delist.csv"); FD = FD[FD["стратегия"] == "делистинг"].set_index(["монета", "вход"])


def year(y):
    ns = dict(globals()); exec(re.sub(r"\b2026\b", str(y), base[base.index("def load"):base.index("def sim")]), ns)
    A = ns["load"](); A = A[~A["стратегия"].isin(["шорт", "новости"])].copy()
    l3 = A[A["стратегия"] == "L3"]; by = {m: g for m, g in TT.groupby("монета")}; keep = []; miss = 0
    for i, m, v in zip(l3.index, l3["монета"], l3["вход"]):
        g = by.get(m)
        j = None if g is None else (g["T"] - v).abs()
        if j is None or j.min() > 2 * H: miss += 1; keep.append(False); continue
        t = g.loc[j.idxmin()]; keep.append(bool(t["top_acc"] < 0.7 or t["taker"] > 1.4))
    ok = np.zeros(len(A), bool); is3 = (A["стратегия"] == "L3").to_numpy(); ok[~is3] = True; ok[is3] = keep; A = A[ok]
    d = (A["стратегия"] == "делистинг").to_numpy(); r = A["r"].to_numpy(float).copy(); nf = 0
    for i in np.nonzero(d)[0]:
        k = (A["монета"].iloc[i], A["вход"].iloc[i])
        if k in FD.index: r[i] = float(np.atleast_1d(FD.loc[k, "с фандингом"])[0])
        else: nf += 1
    A["r"] = r
    n = NF[(NF["год"] == y) & (NF["оборот $M"] >= 10)]
    A = pd.concat([A, pd.DataFrame({"стратегия": "новости", "монета": n["монета"], "вход": n["вход"], "выход": n["вход"] + 5 * D, "r": n["120ч"]})]).dropna(subset=["r"])
    print(y, "L3 без данных фильтра", miss, "делистинг без фандинга", nf, "NaN", A.r.isna().sum())
    return A.reset_index(drop=True)


def sim2(A, seed, slip=0.0, excl=()):
    rng = np.random.default_rng(seed); X = A[~A["стратегия"].isin(excl)].copy(); X["z"] = rng.random(len(X)); X["p"] = X["стратегия"].map(PR)
    X = X.sort_values(["вход", "p", "z"]); eq = pk = 100.; dd = 0.; op = []; c = {}; cn = {}; path = []
    def close(t):
        nonlocal eq, pk, dd
        for o in sorted([o for o in op if o[0] <= t]):
            g = o[2] * 2 * (o[1] - slip) / 100; eq += g; c[o[4]] = c.get(o[4], 0) + g; op.remove(o); pk = max(pk, eq); dd = max(dd, 1 - eq / pk); path.append((o[0], eq))
    for v in X.itertuples(index=False):
        close(v.вход); k = K.get(v.стратегия, 1.)
        if sum(o[5] for o in op) + k > 4 + 1e-9 or v.монета in [o[3] for o in op] or (v.стратегия in MAXS and sum(o[4] == v.стратегия for o in op) >= MAXS[v.стратегия]): continue
        m = min((eq - 10) / 4 * k, eq - sum(o[2] for o in op) - 10.3)
        if m < 2: continue
        op.append((v.выход, v.r, m, v.монета, v.стратегия, k)); cn[v.стратегия] = cn.get(v.стратегия, 0) + 1
    close(10 ** 16); return eq, dd * 100, c, cn, path


L = [DOC, ""]
for y in (2025, 2026):
    A = year(y); L += [f"## {y}", "", A.groupby("стратегия").r.agg(["size", "mean", "median"]).round(2).to_markdown(), "", "| вариант | худший | 5% | медиана | 95% | лучший | просадка мед | худшая |", "|---|---|---|---|---|---|---|---|"]
    for lab, kw in (("как в бою", {}), ("−0,5% проскальзывания на сделку", {"slip": .5}), ("−1% проскальзывания", {"slip": 1.}), ("без Upbit", {"excl": ("upbit",)}), ("без новостей", {"excl": ("новости",)}), ("без делистинга", {"excl": ("делистинг",)})):
        R = [sim2(A, s, **kw) for s in range(500)]; e = np.array([r[0] for r in R]); d = np.array([r[1] for r in R]); o = np.argsort(e)
        L.append(f"| {lab} | ${e.min():,.0f} | ${np.percentile(e, 5):,.0f} | **${np.median(e):,.0f}** | ${np.percentile(e, 95):,.0f} | ${e.max():,.0f} | {np.median(d):.0f}% | {d.max():.0f}% |")
        if lab == "как в бою":
            keep = []
            for nm, r in (("медианный", R[o[250]]), ("худший", R[o[0]])):
                p = pd.DataFrame(r[4], columns=["t", "eq"]); p["м"] = pd.to_datetime(p.t, unit="ms").dt.strftime("%Y-%m"); q = p.groupby("м").eq.last()
                keep += [f"{nm}: вклад $ {({k: round(v) for k, v in sorted(r[2].items(), key=lambda x: -x[1])})}, сделок {r[3]}", "помесячно: " + ", ".join(f"{m} ${v:,.0f} ({(v / pv - 1) * 100:+.0f}%)" for m, v, pv in zip(q.index, q, [100.] + list(q[:-1])))]
    L += [""] + keep + [""]
open("results/combo_live22_summary.md", "w").write("\n".join(L)); print("\n".join(L))
