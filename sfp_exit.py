"""Ложный пробой: перебор выходов по часовым свечам. Подбор 2021–2024, проверка 2025–2026. Стоп и тейк в одном часе → стоп. Фандинг, −0,3%."""
import numpy as np, pandas as pd
S = pd.read_csv("results/ta_short/sfp_in.csv"); z = np.load("results/ta_short/sfp_path.npz"); P0, F0 = z["p"].astype(float), z["f"].astype(float); N0 = 12
ok = np.isfinite(P0[:, N0:N0 + 48, 0]).all(1) & (S["ранг оборота"] >= .7).to_numpy(); S = S[ok].reset_index(drop=True); P0, F0 = P0[ok], F0[ok]
for j in range(1, P0.shape[1]):                                        # делист/дыра: держим последнюю цену
    m = ~np.isfinite(P0[:, j, 0]); P0[m, j] = P0[m, j - 1, 3:4]
E0 = P0[:, N0, 0]; wick = np.nanmax(P0[:, N0 - 4:N0, 1], 1); n = len(S)
def run(sl=10, tk=20, days=14, be=None, trail=None, half=None, lim=0, cut=None):
    o, h, l, c = (P0[:, N0:, k] for k in range(4)); f = F0[:, N0:]; T = int(days * 24); start = np.zeros(n, int); e = E0.copy()
    if lim:
        e = E0 * (1 + lim / 100); hit = h[:, :24] >= e[:, None]; start = np.where(hit.any(1), hit.argmax(1), -1)
    st = (np.clip(wick * 1.005 / e - 1, .02, .2) if sl == "тень" else np.full(n, sl / 100)); s = e * (1 + st); t = e * (1 - tk / 100) if tk else np.zeros(n); live = start >= 0; r = np.full(n, np.nan); ex = np.zeros(n, int); lo = e.copy(); got = np.zeros(n); w = np.ones(n)
    for j in range(336):
        a = live & (j >= start); fresh = a & (j == start) & (lim > 0)
        if not a.any() and not (live & (start > j)).any(): break
        b = a & (h[:, j] >= s) & ~(fresh & (h[:, j] < s)); px = np.maximum(s, np.where(fresh, 0, o[:, j])); r[b] = got[b] + w[b] * (1 - px[b] / e[b]) * 100 + f[b, j] - f[b, start[b]]; ex[b] = j; live &= ~b; a &= ~b & ~fresh
        if half: q = a & (w == 1) & (l[:, j] <= e * (1 - half / 100)); got[q] = .5 * half; w[q] = .5; s[q] = np.minimum(s[q], e[q])
        d = a & (l[:, j] <= t) if tk else a & False; r[d] = got[d] + w[d] * (1 - np.minimum(t, o[:, j])[d] / e[d]) * 100 + f[d, j] - f[d, start[d]]; ex[d] = j; live &= ~d; a &= ~d
        lo[a] = np.minimum(lo[a], l[a, j])
        if be: q = a & (lo <= e * (1 - be / 100)); s[q] = np.minimum(s[q], e[q] * .998)
        if trail: q = a & (lo <= e * (1 - trail[0] / 100)); s[q] = np.minimum(s[q], lo[q] * (1 + trail[1] / 100))
        q = a & (j - start >= T - 1)
        if cut: q |= a & (j - start == cut * 24 - 1) & (c[:, j] >= e)
        r[q] = got[q] + w[q] * (1 - c[q, j] / e[q]) * 100 + f[q, j] - f[q, start[q]]; ex[q] = j; live &= ~q
    return r - .3, start, (ex - start + 1) / 24
B = (S["btc50"] < 0).to_numpy(); TR = (S.y <= 2024).to_numpy()
def stat(r, M): x = pd.Series(r[M]).groupby(S.w[M].to_numpy()).mean().dropna(); return x.mean(), x.std() / len(x) ** .5
def row(nm, kw, M):
    r, s0, dd = run(**kw); g = np.isfinite(r); y = S.y.to_numpy(); a, b = stat(r, M & TR), stat(r, M & ~TR); return {"вариант": nm, "21-24": a[0], "±": a[1], "25-26": b[0], "± ": b[1], "сделка": np.nanmean(r[M]), "плюс%": (r[M & g] > 0).mean() * 100, "дней": dd[M & g].mean(), "на слот-день": np.nanmean(r[M]) / dd[M & g].mean(), "n": int((M & g).sum()), **{str(k): np.nanmean(r[M & (y == k)]) for k in range(2021, 2027)}}
if __name__ == "__main__":
    base = dict(sl=10, tk=20, days=14); L = [("сейчас 10/20/14", base)] + [(f"тейк {t}", {**base, "tk": t}) for t in (3, 5, 7, 10, 15, 30, 40)] + [("без тейка", {**base, "tk": None})] + [(f"срок {d}д", {**base, "days": d}) for d in (1, 2, 3, 5, 7, 10)] + [(f"стоп {s}", {**base, "sl": s}) for s in (4, 6, 8, 15, 20, "тень")]
    L += [(f"безубыток после {b}", {**base, "be": b}) for b in (3, 5, 8, 12)] + [(f"трейл {a}/{b}", {**base, "tk": None, "trail": (a, b)}) for a, b in ((5, 5), (8, 5), (8, 8), (12, 6), (12, 10), (15, 8))] + [(f"половина на {h}", {**base, "half": h}) for h in (5, 7, 10)] + [(f"лимит +{x}", {**base, "lim": x}) for x in (1, 2, 3, 5)] + [(f"резать если не в плюсе через {c}д", {**base, "cut": c}) for c in (1, 2, 3)]
    for nm, M in (("ВСЕ (тренд вниз, оборот верх 30%)", np.ones(n, bool)), ("BTC НИЖЕ MA50", B)): print("\n" + nm); print(pd.DataFrame([row(a, k, M) for a, k in L]).round(1).to_string(index=False))
    G = []
    for sl in (5, 7, 10, 15, 20, "тень"):
        for tk in (5, 7, 10, 15, 20, 30):
            for d in (2, 4, 7, 14):
                for ad, kw in (("", {}), ("лим2", {"lim": 2}), ("лим3", {"lim": 3}), ("бу5", {"be": 5}), ("рез2", {"cut": 2})): G.append(row(f"{sl}/{tk}/{d} {ad}", dict(sl=sl, tk=tk, days=d, **kw), B))
    G = pd.DataFrame(G); print("\nСЕТКА, BTC ниже MA50: 720 вариантов; корреляция 21–24 с 25–26:", G["21-24"].corr(G["25-26"]).round(2), "| плюс в обоих:", ((G["21-24"] > 0) & (G["25-26"] > 0)).mean().round(2)); print("лучшие по 21–24:"); print(G.sort_values("21-24", ascending=False).head(12).round(1).to_string(index=False)); print("лучшие по 21–24 на слот-день:"); G["сд"] = G["21-24"] / G["дней"]; print(G.sort_values("сд", ascending=False).head(12).round(2).to_string(index=False))
