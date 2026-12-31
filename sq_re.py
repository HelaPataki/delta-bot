"""«Сквиз»: повторный вход после стопа, если цена вернулась (31.12.2026, после MAGMA). ЗАФИКСИРОВАНО ДО ЗАПУСКА.
Все события 2021–2026 по боевому правилу. Первая сделка — как в бою (стоп 15, после +50% откат 10%, 14 дней). После СТОПА (не подвижного) ждём d дней; цена коснулась уровня = вход × k (или максимум с входа до стопа) → лонг по уровню
(или по открытию, если проскочила), выход такой же, срок новых 14 дней. До n раз. Ещё для сравнения — просто более широкий стоп без повтора. 5-минутки, фандинг, −0,1%. Подбор 2021–24 и 2025, проверка 2026."""
import datetime as dt
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import big_day as G
G.LAST = dt.date(2026, 12, 29); PL, B = G.PL, G.B
LV = {"0.95": .95, "1.00": 1., "1.05": 1.05, "1.10": 1.1, "макс": 0}; WD = (1, 3, 7, 14)


def ex(o, h, l, c, j, e, st=15, act=50, cb=10, days=14):
    m = min(days * 288, len(o) - j); H, L, O = h[j:j + m] / e, l[j:j + m] / e, o[j:j + m] / e; pk = np.maximum(np.r_[1., np.maximum.accumulate(H)[:-1]], 1); s = np.where(pk >= 1 + act / 100, np.maximum(1 - st / 100, pk * (1 - cb / 100)), 1 - st / 100); w = np.flatnonzero(L <= s)
    if len(w): i = w[0]; return (min(s[i], O[i] if i else s[i]) - 1) * 100, j + i, s[i] <= 1 - st / 100 + 1e-9
    return (c[j + m - 1] / e - 1) * 100, j + m - 1, False


def one(a):
    s, g = a; R = []
    try:
        ms = sorted({(pd.to_datetime(t, unit="ms") + pd.Timedelta(days=q)).date().replace(day=1) for t in g["вход"] for q in (0, 14, 30, 45, 60)}); k = G.kl(s, "5m", [m for m in ms if m <= G.LAST])
        if k is None: return []
        t, o, h, l, c = (k[x].to_numpy() for x in ("t", "o", "h", "l", "c")); F = [PL.zip_csv(f"{B}/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip") for m in ms if m <= dt.date(2026, 11, 1)]; F = [f for f in F if f is not None]; ft, fr = np.array([0.]), np.array([0., 0.])
        if F: f = pd.concat(F); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1).sort_values("t"); ft = f.t.to_numpy(); fr = np.r_[0, f.r.cumsum().to_numpy()] * 100
        fc = lambda i: fr[np.searchsorted(ft, t[i] + 60000, side="right")]
        for r in g.to_dict("records"):
            j = int(np.searchsorted(t, r["вход"]))
            if j >= len(t) or t[j] - r["вход"] > 6e5: continue
            e = o[j]; y, x, stp = ex(o, h, l, c, j, e); z = {"монета": s, "вход": r["вход"], "y": r["y"], "ls": r["ls"], "r": y - fc(x) + fc(j) - .1, "x": t[x], "стоп": stp}
            for st in (10, 20, 25, 30, 40): yy, xx, _ = ex(o, h, l, c, j, e, st=st); z[f"ст{st} r"] = yy - fc(xx) + fc(j) - .1; z[f"ст{st} x"] = t[xx]
            if stp:
                mx = h[j:x + 1].max()
                for nm, kf in LV.items():
                    lv = e * kf if kf else mx
                    for n in range(1, 4):  # до трёх повторов подряд от одного уровня
                        q = x + 1 if n == 1 else xx + 1; w = np.flatnonzero(h[q:q + 14 * 288] >= lv)
                        if not len(w): break
                        i = q + w[0]; fill = max(lv, o[i]); yy, xx, ss = ex(o, h, l, c, i, fill); z[f"{nm} п{n} ч"] = (i - q) / 12; z[f"{nm} п{n} t"] = t[i]; z[f"{nm} п{n} x"] = t[xx]; z[f"{nm} п{n} r"] = yy - fc(xx) + fc(i) - .1
                        if not ss: break
            R.append(z)
    except Exception as ee: print(s, repr(ee), flush=True)  # noqa: BLE001
    return R


if __name__ == "__main__":
    b = pd.read_csv("results/big_day/body_events.csv.gz"); b = b[(b["край"] == -1) & (b["вход"] == "по") & (b.x >= 10) & (b["об день"] >= 3) & (b.ls < .5)]; T = pd.DataFrame({"монета": b.s, "вход": b.t, "y": b.y, "ls": b.ls})
    T = pd.concat([T, pd.DataFrame([("MAGMAUSDT", int(pd.Timestamp("2026-12-29", tz="UTC").timestamp() * 1000), 2099, .42)], columns=T.columns)])
    with ProcessPoolExecutor(4) as x: R = [z for y in x.map(one, list(T.groupby("монета"))) for z in y]
    X = pd.DataFrame(R); X.to_csv("results/hold/sq_re.csv.gz", index=False); print(len(T), len(X), X.y.value_counts().to_dict())
