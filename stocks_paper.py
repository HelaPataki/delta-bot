"""БУМАГА с 23.12.2026: шорт акции после взлёта за день (закрытие Нью-Йорка к закрытию). Правила ЗАФИКСИРОВАНЫ 23.12.2026, не менять:
взлёт ≥12% и отдельно ≥15%; оборот ≥ $5M (медиана 5 дней); вход через час после закрытия; 5 торговых дней; стоп 30%; до 3 новых в день;
одна акция — не чаще раза в 5 торговых дней; комиссия+проскальзывание 0,2%, фандинг. Фон — все акции с тем же оборотом в тот же день.
Считается целиком по архиву Binance задним числом: FROM=2026-12-23 python stocks_paper.py → results/stocks/paper.csv, paper.md."""
import datetime as dt, os
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
import numpy as np, pandas as pd
import history as Hst, pump_life as PL, tradfi
H = 3_600_000; NY = ZoneInfo("America/New_York"); FROM = os.environ.get("FROM") or "2026-12-23"
NOT = {x + "USDT" for x in "XAU XAG XPD XPT NATGAS COPPER CL BZ USDBRL".split()}; TODAY = dt.datetime.now(dt.timezone.utc).date(); A0 = pd.Timestamp(FROM).date() - dt.timedelta(days=35)


def files(s, kind):
    P = []
    for m in Hst.months(A0, TODAY):
        if kind == "f": P.append(PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip")); continue
        x = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{s}/1h/{s}-1h-{m:%Y-%m}.zip"); P.append(x)
        if x is None and (TODAY - m).days < 40:
            d = m
            while d < TODAY and d.month == m.month: P.append(PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{s}/1h/{s}-1h-{d:%Y-%m-%d}.zip")); d += dt.timedelta(days=1)
    P = [p for p in P if p is not None]
    return pd.concat(P) if P else None


def one(s):
    try:
        k = files(s, "k")
        if k is None: return []
        k = k[pd.to_numeric(k.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4, 7]].astype(float).set_axis(list("tohlcq"), axis=1).drop_duplicates("t").sort_values("t").reset_index(drop=True)
        u = pd.to_datetime(k.t, unit="ms", utc=True); dq = k.q.groupby(u.dt.date).sum(); w = pd.to_datetime(dq.index).dayofweek
        if s in NOT or not (s in tradfi.TRADFI or (len(dq) >= 20 and dq[w < 5].median() >= 5e5 and dq[w >= 5].median() <= .25 * dq[w < 5].median())): return []
        f = files(s, "f"); f = f.iloc[:, [0, 2]].set_axis(["t", "r"], axis=1).apply(pd.to_numeric, errors="coerce").dropna() if f is not None else pd.DataFrame({"t": [], "r": []})
    except Exception as e: print(s, repr(e)); return []  # noqa: BLE001
    n_ = u.dt.tz_convert(NY); I = np.flatnonzero(((n_.dt.hour == 15) & (n_.dt.dayofweek < 5)).to_numpy()); t, o, h, l, c, q = (k[x].to_numpy() for x in "tohlcq"); R = []
    for n in range(1, len(I)):
        i, p = I[n], I[n - 1]; mv = (c[i] / c[p] - 1) * 100; a = i + 2; liq = np.median([q[max(0, i - 24 * j - 23):i - 24 * j + 1].sum() for j in range(1, 6)]) / 1e6
        if t[i] < pd.Timestamp(FROM).value // 10**6 or abs(mv) > 60 or liq < 5 or a >= len(o) or t[a] - t[i] != 2 * H: continue
        r = {"акция": s, "t": int(t[a]), "день": str(n_.iloc[i].date()), "ход %": round(mv, 2), "оборот $M": round(liq, 1), "дней": n, "вход": o[a], "итог %": np.nan}
        if n + 5 < len(I) and I[n + 5] + 2 < len(o):
            z = I[n + 5] + 2; px, te = o[z], t[z]; w_ = np.flatnonzero(h[a:z] >= o[a] * 1.3)
            if len(w_): px = max(o[a] * 1.3, o[a + w_[0]]); te = t[a + w_[0]]
            if .3 < px / o[a] < 2.5: r["выход"] = px; r["стоп"] = bool(len(w_)); r["итог %"] = round((1 - px / o[a]) * 100 + f[(f.t > t[a]) & (f.t <= te)].r.sum() * 100 - .2, 2)
        R.append(r)
    return R


if __name__ == "__main__":
    os.makedirs("results/stocks", exist_ok=True)
    with ThreadPoolExecutor(10) as ex: A = pd.DataFrame([x for y in ex.map(one, Hst.list_symbols()) for x in y])
    L = [__doc__, "", f"Акций {A['акция'].nunique()}, дни {A['день'].min()} … {A['день'].max()}", "", "| взлёт | сделок закрыто | средняя % | медиана % | в плюсе | стопов | худшая | фон тех же дней % |", "|---|---|---|---|---|---|---|---|"]; bg = A.groupby("день")["итог %"].mean(); keep = []
    for th in (12, 15):
        X = A[A["ход %"] >= th].sort_values(["акция", "t"]); last = {}; K = []
        for i, s, n in zip(X.index, X["акция"], X["дней"]):
            if n - last.get(s, -99) >= 5: K.append(i); last[s] = n
        X = X.loc[K].sort_values(["t", "ход %"], ascending=[True, False]).groupby("t").head(3); r = X["итог %"].dropna(); keep.append(X.assign(порог=th))
        L.append(f"| ≥{th}% | {len(r)} | {r.mean():+.2f} | {r.median():+.2f} | {(r > 0).mean():.0%} | {int(X.loc[r.index, 'стоп'].sum()) if len(r) else 0} | {r.min():+.1f} | {X['день'].map(bg)[r.index].mean():+.2f} |")
    pd.concat(keep).to_csv("results/stocks/paper.csv", index=False); open("results/stocks/paper.md", "w").write("\n".join(L)); print("\n".join(L[2:]))
