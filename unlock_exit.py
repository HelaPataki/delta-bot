"""Выход из шорта под разблокировку (30.12.2026, просьба Анастасии после MAV). ЗАФИКСИРОВАНО ДО ЗАПУСКА.
Вход 00:00 UTC за 5 дней; сейчас стоп 15, тейк 10, 6 дней. Варианты: тейк × срок × стоп; безубыток после хода a; подвижный стоп (включение a, откат c) с тейком 10 и без;
5-минутки, фандинг, −0,1%. Минимум — только по прошлым свечам; пробой по открытию, если оно хуже; в одной свече стоп раньше тейка.
Три периода: 2021–24, 2025, 2026; брать только то, что лучше нынешнего во всех трёх, и чтобы соседи были такими же. Живые сделки (19.11–30.12) — отдельно, подбирать по ним нельзя."""
import datetime as dt
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import big_day as G
G.LAST = dt.date(2026, 12, 29); PL, B = G.PL, G.B; D = 86400000
V = {}
for tk in (4, 5, 6, 7, 8, 9, 10, 12, 15, 0):
    for d in (1, 2, 3, 4, 5, 6): V[f"т{tk} {d}д"] = (15, tk, d, None, None)
for st in (5, 8, 10, 12, 20): V[f"ст{st} т10 6д"] = (st, 10, 6, None, None)
for a in (3, 4, 5, 6, 7, 8): V[f"бу{a} т10 6д"] = (15, 10, 6, ("бу", a, 0), None)
for a in (3, 5, 7):
    for d_ in (2, 3, 4, 5): V[f"т10, с {d_}-го дня т{a}"] = (15, 10, 6, None, (d_, a))
for a in (4, 5, 6, 7, 8):
    for c in (2, 3, 4, 5):
        for tk in (10, 0): V[f"подв{a}/{c} т{tk} 6д"] = (15, tk, 6, ("п", a, c), None)


def ex(o, h, l, c, st, tk, d, tr, late):
    e = o[0]; m = min(d * 288, len(o)); H, L, O = h[:m] / e, l[:m] / e, o[:m] / e; mn = np.r_[1., np.minimum.accumulate(L)[:-1]]; s = np.full(m, 1 + st / 100)
    if tr: s = np.where(mn <= 1 - tr[1] / 100, np.minimum(s, 1. if tr[0] == "бу" else mn * (1 + tr[2] / 100)), s)
    T = np.full(m, 1 - tk / 100 if tk else 0.)
    if late: T[(late[0] - 1) * 288:] = 1 - late[1] / 100
    a = np.flatnonzero(H >= s); b = np.flatnonzero(L <= T); i = a[0] if len(a) else 10**9; j = b[0] if len(b) else 10**9
    if i <= j and i < 10**9: return (1 - max(s[i], O[i])) * 100, i
    if j < 10**9: return (1 - min(T[j], O[j])) * 100, j
    return (1 - c[m - 1] / e) * 100, m - 1


def one(a):
    s, g = a; R = []
    try:
        ms = sorted({(pd.to_datetime(t, unit="ms") + pd.Timedelta(days=q)).date().replace(day=1) for t in g["вход"] for q in (0, 6)}); k = G.kl(s, "5m", [m for m in ms if m <= G.LAST])
        if k is None: print("нет", s); return []
        t, o, h, l, c = (k[x].to_numpy() for x in ("t", "o", "h", "l", "c")); F = [PL.zip_csv(f"{B}/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip") for m in ms if m <= dt.date(2026, 11, 1)]; F = [f for f in F if f is not None]; ft, fr = np.array([0.]), np.array([0., 0.])
        if F: f = pd.concat(F); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1).sort_values("t"); ft = f.t.to_numpy(); fr = np.r_[0, f.r.cumsum().to_numpy()] * 100
        fc = lambda x: fr[np.searchsorted(ft, x + 60000, side="right")]
        for r in g.to_dict("records"):
            j = int(np.searchsorted(t, r["вход"]))
            if j >= len(t) or t[j] - r["вход"] > 6e5: continue
            z = dict(r); q = j + 6 * 288; z["макс ход"] = (1 - l[j:q].min() / o[j]) * 100; z["против"] = (h[j:q].max() / o[j] - 1) * 100; z["сут"] = min(6, (len(t) - j) / 288)
            for nm, v in V.items(): y, m = ex(o[j:], h[j:], l[j:], c[j:], *v); z[nm] = round(y + fc(t[j + m]) - fc(t[j]) - .1, 3); z["ч " + nm] = round((m + 1) / 12, 2)
            R.append(z)
    except Exception as e: print(s, repr(e), flush=True)  # noqa: BLE001
    return R


if __name__ == "__main__":
    P = pd.read_csv("results/hold/paths.csv.gz"); P = P[(P.v == "нов") & (P["стратегия"] == "разблокировка")][["монета", "вход", "выход", "r", "y"]]; P["п"] = P.y.astype(str)
    Q = pd.read_csv("results/unlock_exit/old.csv"); Q["п"] = "2021–24"
    L_ = [("H", "11-19"), ("MON", "11-20"), ("RESOLV", "11-22"), ("GUN", "11-25"), ("EIGEN", "11-26"), ("LISTA", "12-16"), ("ZRO", "12-16"), ("H", "12-19"), ("RESOLV", "12-23"), ("MAV", "12-27"), ("EIGEN", "12-27")]
    L_ = pd.DataFrame([(s + "USDT", int(pd.Timestamp(f"2026-{d}", tz="UTC").timestamp() * 1000)) for s, d in L_], columns=["монета", "вход"]); L_["п"] = "живые"
    T = pd.concat([P, Q, L_], ignore_index=True)
    with ProcessPoolExecutor(4) as x: R = [z for y in x.map(one, list(T.groupby("монета"))) for z in y]
    X = pd.DataFrame(R); X.to_csv("results/unlock_exit/all.csv.gz", index=False); print(len(T), len(X), X["п"].value_counts().to_dict())
