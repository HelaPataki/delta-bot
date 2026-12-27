"""Широкий откат на выходе у L3, L3 ⚡ и «сквиза» (27.12.2026). ЗАФИКСИРОВАНО ДО ЗАПУСКА. Сделки — results/hold/paths (v=нов), 5-минутки, фандинг, −0,1%.
Сейчас: стоп 10 (сквиз 15), после +20% откат 10% от максимума, 14 дней (⚡ 5). Варианты: включение a × откат c × срок; ступени; половина. Подбор 2025, проверка 2026.
Максимум — только по прошлым свечам; пробой по открытию, если оно хуже."""
import datetime as dt, itertools
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import big_day as G
PL, B = G.PL, G.B; T = pd.read_csv("results/hold/paths.csv.gz"); T = T[(T.v == "нов") & T["стратегия"].isin(["L3", "L3f", "кс"])][["стратегия", "монета", "вход", "выход", "r", "y"]].reset_index(drop=True); T["i"] = T.index
TR = {f"вкл{a} откат{c}": [(a, c)] for a in (20, 30, 50) for c in (10, 15, 20, 25, 30, 40)}
TR.update({"ступени 20:10 50:20 100:30": [(20, 10), (50, 20), (100, 30)], "ступени 20:10 50:15 100:25": [(20, 10), (50, 15), (100, 25)], "ступени 20:15 50:25 100:35": [(20, 15), (50, 25), (100, 35)], "ступени 20:10 100:20": [(20, 10), (100, 20)], "ступени 20:10 40:20": [(20, 10), (40, 20)]})
HV = {f"½ откат10 + ½ {n}": n for n in ("вкл20 откат20", "вкл20 откат25", "вкл20 откат30", "вкл20 откат40", "вкл50 откат30")}


def ex(o, h, l, c, st, tr, n):
    e = o[0]; m = min(n, len(o)); H, L, O = h[:m] / e, l[:m] / e, o[:m] / e; pk = np.r_[1., np.maximum.accumulate(H)[:-1]]; pk = np.maximum(pk, 1); s = np.full(m, 1 - st / 100)
    for a, cb in tr: s = np.where(pk >= 1 + a / 100, np.maximum(s, pk * (1 - cb / 100)) if len(tr) == 1 else np.maximum(1 - st / 100, pk * (1 - cb / 100)), s)
    w = np.flatnonzero(L <= s)
    if len(w): return (min(s[w[0]], O[w[0]]) - 1) * 100, w[0]
    return (O[n] / 1 - 1) * 100 if False else (c[m - 1] / e - 1) * 100, m - 1


def one(a):
    s, g = a
    try:
        ms = sorted({(pd.to_datetime(t, unit="ms") + pd.Timedelta(days=q)).date().replace(day=1) for t in g["вход"] for q in (0, 10, 20, 31)}); ms = [m for m in ms if m <= G.LAST]; k = G.kl(s, "5m", ms)
        if k is None: return []
        t, o, h, l, c = (k[x].to_numpy() for x in ("t", "o", "h", "l", "c")); F = [PL.zip_csv(f"{B}/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip") for m in ms if m <= dt.date(2026, 11, 1)]; F = [f for f in F if f is not None]; ft, fr = np.array([0.]), np.array([0., 0.])
        if F: f = pd.concat(F); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1).sort_values("t"); ft = f.t.to_numpy(); fr = np.r_[0, f.r.cumsum().to_numpy()] * 100
        fc = lambda x: fr[np.searchsorted(ft, x + 60000, side="right")]; R = []
        for r in g.to_dict("records"):
            j = int(np.searchsorted(t, r["вход"]))
            if j >= len(t) or t[j] - r["вход"] > 6e5: continue
            st = 15 if r["стратегия"] == "кс" else 10; z = {"i": r["i"], "пик30": (h[j:j + 8640].max() / o[j] - 1) * 100, "дней данных": min(30, (len(t) - j) / 288)}
            for days in ((5, 14, 30) if r["стратегия"] == "L3f" else (14, 30)):
                n = days * 288; S = {}
                for nm, tr in TR.items(): y, m = ex(o[j:], h[j:], l[j:], c[j:], st, tr, n); S[nm] = (y - (fc(t[j + m]) - fc(t[j])) - .1, m)
                for nm, b in HV.items(): p, q = S["вкл20 откат10"], S[b]; S[nm] = ((p[0] + q[0]) / 2, max(p[1], q[1]))
                for nm, (y, m) in S.items(): z[f"{nm} {days}д"] = round(y, 3); z[f"ч {nm} {days}д"] = round((m + 1) / 12, 2)
            R.append(z)
        return R
    except Exception as e: print(s, repr(e), flush=True); return []  # noqa: BLE001


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as x: R = [z for y in x.map(one, list(T.groupby("монета"))) for z in y]
    X = T.merge(pd.DataFrame(R), on="i", how="left"); X.to_csv("results/hold/wide_trail.csv.gz", index=False, float_format="%.6g"); print(len(X), X["пик30"].notna().mean())
