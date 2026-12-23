"""Фильтр «сомнительных» монет: порог подбираем на 2023–2025, проверяем на 2026. L3 (и дельта-лонг для справки)."""
import numpy as np, pandas as pd
R = pd.read_csv("results/l3_pit/events_feat.csv"); R["y"] = pd.to_datetime(R.t, unit="ms").dt.year; X = R[R.s == "L3"].copy()
F = ["возраст", "от макс", "от макс90", "ход7", "ход30", "ход90", "оборот7 $M", "об7/30", "красных30", "к MA20", "к MA50", "вол30", "фанд7", "BTC30", "BTC к MA50", "об/капа %", "капа $M", "24ч до %", "up"]
tr, te = X[X.y <= 2025], X[X.y == 2026]; print("подбор", len(tr), tr.r.mean().round(2), "проверка", len(te), te.r.mean().round(2))
rows = []
for f in F:
    q = tr[f].quantile([1 / 3, 2 / 3]).to_numpy(); r = {"признак": f, "пороги": f"{q[0]:.1f} / {q[1]:.1f}"}
    for n, d in (("23-25", tr), ("26", te)):
        b = np.digitize(d[f], q); b = np.where(d[f].isna(), 9, b); r.update({f"{n} {k}": f"{d.r[b == i].mean():+.1f} ({(b == i).sum()})" for i, k in enumerate(("низ", "сред", "верх"))})
    rows.append(r)
print(pd.DataFrame(rows).to_markdown(index=False))
# фильтры: оставить ≥/≤ порог (20..80 перцентиль), остаётся ≥50% сделок, лучше на 2023-24 и 2025 порознь → проверка 2026
C = []
for f in F:
    for p in (20, 30, 40, 50, 60, 70, 80):
        th = tr[f].quantile(p / 100)
        for sg in (1, -1):
            k = lambda d: d[(d[f] * sg >= th * sg)]
            a, b = k(tr), k(te)
            if len(a) < len(tr) * .5: continue
            e = [k(d).r.mean() - d.r.mean() for d in (tr[tr.y <= 2024], tr[tr.y == 2025])]
            C.append((f, "≥" if sg > 0 else "≤", round(th, 2), len(a), a.r.mean(), a.r.sum(), min(e), len(b), b.r.mean(), b.r.sum()))
C = pd.DataFrame(C, columns=["признак", "", "порог", "n подбор", "ср", "сумма", "мин. улучшение", "n 2026", "ср 2026", "сумма 2026"]).round(2)
C = C.sort_values("ср", ascending=False); G = C[C["мин. улучшение"] > 0]; print("прошли подбор", len(G), "из", len(C)); print(G.head(20).to_markdown(index=False))
print("доля прошедших, что лучше и в 2026:", (G["ср 2026"] > te.r.mean()).mean(), "корреляция улучшений", np.corrcoef(C["ср"], C["ср 2026"])[0, 1].round(2))
from numpy.linalg import lstsq
Z = X[F].copy(); Z = Z.fillna(tr[F].median()); Z = Z.rank(pct=True) - .5; T = (X.y <= 2025).to_numpy(); P = np.zeros(len(X)); M = np.c_[np.ones(len(X)), Z]; w = np.linalg.solve(M[T].T @ M[T] + 20 * np.eye(M.shape[1]), M[T].T @ X.r[T]); s = M @ w
for c in (0, .3, .5): print("общая оценка, отсечь", c, "→ 2026:", X.r[~T & (s >= np.quantile(s[T], c))].agg(["size", "mean"]).round(2).tolist())
L = R[R.s == "лонг"]; print("дельта", len(L)); print(pd.DataFrame([{ "признак": f, "ниже медианы": round(L.r[L[f] < L[f].median()].mean(), 2), "выше": round(L.r[L[f] >= L[f].median()].mean(), 2)} for f in F if L[f].notna().any()]).to_markdown(index=False))
