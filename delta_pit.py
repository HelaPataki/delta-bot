"""Дельта-лонг на ВСЕХ монетах архива (в т.ч. делистнутых и упавших ниже $10M), 2022–20.12.2026. 23.12.2026.
Сигнал как у бота: 4h-свеча, оборот ≥ $50k и ≥ ×5 медианы 12 прошлых, дельта ≤ −17%, POC (1m) в нижних 30%, закрытие ≥ POC.
Вход: лимит на POC + 5 тиков, через 2 мин (как сейчас в бою) и 15 мин (прежний тест), живёт до конца следующей 4h-свечи.
Выход: стоп 4,3%; тейк 17,2% либо трейлинг (после +17,2% стоп на 12,9% ниже максимума); 10 дней; фандинг; комиссия 0,1%.
Капа — текущая капа × цена тогда / цена сейчас, НА МОМЕНТ сигнала; нет на CoinGecko → пусто. MODE=prep → shard → combine."""
import datetime as dt, glob, json, os, sys
import numpy as np, pandas as pd
import cg_supply as CG, history as Hst, backtest as B, liq_cap as LC, live_l3 as L3, pump_life as PL
OUT = "results/delta_pit"; H4, MIN, D = 14_400_000, 60_000, 86_400_000
A0, A1 = dt.date(2021, 12, 1), dt.date(2026, 12, 20); T0 = pd.Timestamp("2022-01-01").value // 10**6


def prep():
    os.makedirs(OUT, exist_ok=True); c = CG.fetch()
    u = {s: c.get(Hst.base_asset(s)) for s in Hst.list_symbols() if s not in LC.STOCKS and s not in L3.TRADFI and s != "SNDKUSDT"}
    json.dump(u, open(f"{OUT}/u.json", "w")); print("монет", len(u), "без капы", sum(not v for v in u.values()))


def minutes(s, day):
    f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{s}/1m/{s}-1m-{day:%Y-%m-%d}.zip")
    return None if f is None else f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :6].astype(float).to_numpy()


def k4(s):
    P = []
    for m in Hst.months(A0, A1):
        if (m.year, m.month) == (A1.year, A1.month):
            P += [PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{s}/4h/{s}-4h-{m.replace(day=d):%Y-%m-%d}.zip") for d in range(1, A1.day + 1)]
        else: P.append(PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{s}/4h/{s}-4h-{m:%Y-%m}.zip"))
    P = [p for p in P if p is not None]
    if not P: return None
    f = pd.concat(P); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float); f.columns = Hst.COLS
    return f.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def funding(s, a, b):
    P = []
    for m in Hst.months(a, b):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip")
        if f is not None: P.append(f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1))
    return pd.concat(P) if P else pd.DataFrame({"t": [], "r": []})


def coin(s, rec):
    sup, stat = CG.unit_supply(s, rec)
    k = k4(s)
    if k is None or len(k) < 20: return []
    qv, v, c, t = (k[x].to_numpy() for x in ("quote_volume", "volume", "close", "open_time"))
    vr = qv / k.quote_volume.shift(1).rolling(12, min_periods=12).median().to_numpy(); dl = (2 * k.taker_buy_volume.to_numpy() - v) / v * 100
    out = []
    for i in np.flatnonzero((t >= T0) & (qv >= 5e4) & (vr >= 5) & (dl <= -17)):
        day = dt.datetime.fromtimestamp(t[i] / 1000, dt.timezone.utc).date(); a = minutes(s, day)
        if a is None: continue
        w = a[(a[:, 0] >= t[i]) & (a[:, 0] < t[i] + H4)]
        if len(w) < 60: continue
        j = int(np.argmax(w[:, 5])); poc = (w[j, 2] + w[j, 3]) / 2; hi, lo = w[:, 2].max(), w[:, 3].min()
        pos = (poc - lo) / (hi - lo) * 100 if hi > lo else 50
        if pos > 30 or c[i] < poc: continue
        lvl = poc + 5 * B.infer_tick(a); T = t[i] + H4
        M = [a] + [x for x in (minutes(s, day + dt.timedelta(days=q)) for q in range(1, 13)) if x is not None]
        m = np.concatenate(M); fd = funding(s, day, day + dt.timedelta(days=12)); base = {"монета": s, "t": int(T), "капа $M": sup * c[i] / 1e6 if sup else np.nan, "капа сейчас $M": rec["cap"] / 1e6 if rec else np.nan, "статус": stat, "оборот": qv[i], "vr": vr[i], "дельта": dl[i], "pos": pos}
        for dly in (2, 15):
            z = m[(m[:, 0] >= T + dly * MIN) & (m[:, 0] < T + H4)]; p = m[m[:, 0] < T + dly * MIN]
            if dly == 2:                                             # лимит на покупку, как в бою
                q = np.flatnonzero(z[:, 3] <= lvl); hit = int(q[0]) if len(q) else -1; en = min(lvl, z[hit, 1]) if hit >= 0 else 0
            else:                                                    # касание с любой стороны, как в прежнем тесте
                prev = p[-1, 4] if len(p) else c[i]; hit, en = -1, lvl
                for q in range(len(z)):
                    if z[q, 3] <= lvl <= z[q, 2] or prev < lvl < z[q, 3] or z[q, 2] < lvl < prev: hit = q; break
                    prev = z[q, 4]
            if hit < 0: continue
            ti = z[hit, 0]
            x = m[(m[:, 0] >= ti) & (m[:, 0] < ti + 10 * D)]; r = {}
            for nm in ("тейк", "трейл"):
                sl, top, on, res = en * .957, en, False, None
                for q in range(len(x)):
                    if x[q, 3] <= sl: res = (min(sl, x[q, 1]) if q else sl); break
                    if q == 0: continue
                    if nm == "тейк" and x[q, 2] >= en * 1.172: res = en * 1.172; break
                    top = max(top, x[q, 2]); on = on or top >= en * 1.172
                    if nm == "трейл" and on: sl = max(sl, top * .871)
                te = x[q, 0] + MIN; px = res if res else x[-1, 4]; f = -fd[(fd.t > ti) & (fd.t <= te)].r.sum() * 100
                r[nm] = (px / en - 1) * 100 + f - .1; r[nm + " выход"] = int(te); r[nm + " фандинг"] = f
            out.append({**base, "задержка": dly, "вход": int(ti), "готова": bool(res is not None or x[-1, 0] >= ti + 10 * D - 2 * MIN or ti < 1.795e12), **r})
    return out


def shard():
    k, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); u = json.load(open(os.environ["UNI"])); R = []
    for s in sorted(u)[k::n]:
        try: x = coin(s, u[s]); R += x; print(s, len(x), flush=True)
        except Exception as e: print(s, "ОШИБКА", repr(e), flush=True)  # noqa: BLE001
    os.makedirs(f"{OUT}/parts", exist_ok=True); pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k}.csv", index=False)


def combine():
    A = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv") if os.path.getsize(f) > 5]); A.to_csv(f"{OUT}/all.csv.gz", index=False); print(len(A))


if __name__ == "__main__": {"prep": prep, "shard": shard, "combine": combine}[os.environ.get("MODE", "shard")]()
