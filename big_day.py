"""Ложное обновление тела «огромной» дневной свечи (идея Анастасии 24.12.2026, пример PHA 9–11.09.2026). Все фьючерсы Binance, и делистнутые, 2021–2026.
Сигнал: дневной оборот ≥8× медианы 20 прошлых дней (потом режем ×10/×17/…), ≥$1M. Дальше до 10 дней ждём выход цены за тело (или тень) сигнальной свечи.
  «касание» — первая за этот день 5-минутка, вышедшая за уровень изнутри; вход по уровню, объём — только то, что прошло ДО этой 5-минутки;
  «день»    — день закрылся, за день цена выходила за уровень, объём дня известен целиком; вход по открытию следующего дня.
Уровень «низ» (+1) / «верх» (−1). «против» — обманка (вышли за низ → лонг, за верх → шорт), «по» — за пробоем. напр = направление сделки. «случайно» — случайные минуты тех же дней в обе стороны (контроль).
Выходы по 5-минуткам: стоп × тейк (или без; или подвижный 20/10) × 7/14 дней; стоп и тейк в одной свече — стоп. −0,1% комиссии, −0,1% проскальзывания, фандинг учтён."""
import datetime as dt, glob, os, zlib
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import slide26_fetch as S
Hst, PL = S.Hst, S.PL; OUT = "results/big_day"; A0, LAST = dt.date(2020, 12, 1), dt.date(2026, 12, 22); D = 86_400_000; M5 = 300_000; B = f"{Hst.ARCHIVE}/data/futures/um"
STOPS, TAKES, HOLD = (5, 10, 15, 20, 30), (10, 20, 30, 0, "п"), (7, 14)


def kl(s, i, ms):
    P = []
    for m in ms:
        if (m.year, m.month) == (2026, 12): P += [PL.zip_csv(f"{B}/daily/klines/{s}/{i}/{s}-{i}-2026-12-{d:02d}.zip") for d in range(1, LAST.day + 1)]
        else: P.append(PL.zip_csv(f"{B}/monthly/klines/{s}/{i}/{s}-{i}-{m:%Y-%m}.zip"))
    P = [p for p in P if p is not None]
    if not P: return None
    k = pd.concat(P); k = k[pd.to_numeric(k.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4, 7, 10]].astype(float).set_axis(["t", "o", "h", "l", "c", "q", "bq"], axis=1)
    return k.drop_duplicates("t").sort_values("t").reset_index(drop=True)


def outs(sd, e, i, a, fc, mx):
    """вход по цене e в начале (или внутри) свечи i; свеча входа проверяется на стоп, но не на тейк"""
    t, o, h, l, c = a; z = min(i + 14 * 288, len(t)); O = o[i:z] / e; F, W = ((h[i:z] / e, l[i:z] / e) if sd > 0 else (2 - l[i:z] / e, 2 - h[i:z] / e)); C = c[i:z] / e if sd > 0 else 2 - c[i:z] / e; O = O if sd > 0 else 2 - O
    r = {}; f = lambda m: int(np.argmax(m)) if m.any() else 10 ** 7; fd = lambda j: -sd * (fc[i + j] - fc[i]); F1 = F.copy(); F1[0] = 1; pk = np.maximum.accumulate(np.r_[1, F1[:-1]]); on = pk >= 1.2
    for s in STOPS:
        S_ = 1 - s / 100; js = f(W <= S_)
        for tk in TAKES:
            j2 = f(F1 >= 1 + tk / 100) if tk in (10, 20, 30) else f(on & (W <= pk * .9)) if tk == "п" else 10 ** 7
            for H in HOLD:
                n = min(H * 288, len(C)); full = len(C) >= H * 288
                if min(js, j2) < n:
                    if js <= j2 and not (tk == "п" and j2 == js): j, p = js, min(S_, O[js]) if js else S_
                    else: j = j2; p = 1 + tk / 100 if tk != "п" else min(pk[j] * .9, O[j])
                elif full: j, p = n - 1, C[n - 1]
                else: r[f"с{s} т{tk} {H}д"] = np.nan; continue
                r[f"с{s} т{tk} {H}д"] = (p - 1) * 100 + fd(j) - .2
                if s == 10 or tk == "п": r[f"в с{s} т{tk} {H}д"] = j / 288
    return r


def one(s):
    try: return calc(s)
    except Exception as e: print(s, repr(e), flush=True); return []  # noqa: BLE001


def calc(s):
    d = kl(s, "1d", Hst.months(A0, LAST))
    if d is None or len(d) < 25: return []
    b = d.q.rolling(20).median().shift(1); d["x"] = d.q / b; d["base"] = b; I = np.flatnonzero((d.x >= 8) & (d.q >= 1e6) & (b > 0) & (d.index >= 20)); R = []; cache = {}; g = np.random.default_rng(zlib.crc32(s.encode()))
    F = [PL.zip_csv(f"{B}/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip") for m in sorted({(pd.to_datetime(d.t[i], unit="ms") + pd.DateOffset(months=n)).date().replace(day=1) for i in I for n in (0, 1)}) if m <= dt.date(2026, 11, 1)]; F = [f for f in F if f is not None]
    ft, fr = np.array([0.]), np.array([0., 0.])
    if F: f = pd.concat(F); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1).sort_values("t"); ft = f.t.to_numpy(); fr = np.r_[0, f.r.cumsum().to_numpy()] * 100
    prev = -99
    for i in I:
        rep = i - prev <= 10; prev = i; T0 = int(d.t[i]) + D; a0, a1 = pd.to_datetime(T0, unit="ms").date(), pd.to_datetime(T0 + 25 * D, unit="ms").date(); P = []
        for m in Hst.months(a0, min(a1, LAST)):
            if m not in cache: cache[m] = kl(s, "5m", [m])
            if cache[m] is not None: P.append(cache[m])
        if not P: continue
        k = pd.concat(P); k = k[(k.t >= T0) & (k.t < T0 + 25 * D)]
        if len(k) < 300: continue
        a = tuple(k[z].to_numpy() for z in ("t", "o", "h", "l", "c")); t, o, h, l, c = a; q = np.r_[0, k.q.cumsum().to_numpy()]; fc = fr[np.searchsorted(ft, t + 60000, side="right")]; bs = d.base[i]; dd = ((t - T0) // D).astype(int)
        O_, H_, L_, C_ = d.o[i], d.h[i], d.l[i], d.c[i]; cm = {"s": s, "t0": T0, "x": d.x[i], "сиг$M": d.q[i] / 1e6, "зел": C_ >= O_, "тело%": (C_ / O_ - 1) * 100, "размах%": (H_ / L_ - 1) * 100, "повтор": rep}
        LV = {("тело", 1): min(O_, C_), ("тело", -1): max(O_, C_), ("тень", 1): L_, ("тень", -1): H_, ("тело2%", 1): min(O_, C_) * .98, ("тело2%", -1): max(O_, C_) * 1.02}
        for (nm, sd), lv in LV.items():
            nb = 0
            for n in range(10):
                j = np.flatnonzero(dd == n)
                if len(j) < 2: continue
                A, Z = j[0], j[-1] + 1; pc = np.r_[c[A - 1] if A else C_, c[A:Z - 1]]
                hit = np.flatnonzero((l[A:Z] < lv) & (pc >= lv)) if sd > 0 else np.flatnonzero((h[A:Z] > lv) & (pc <= lv)); out = l[A:Z].min() < lv if sd > 0 else h[A:Z].max() > lv
                if out: nb += 1
                bas = {**cm, "ур": nm, "край": sd, "день": n + 1, "№": nb}
                if len(hit):
                    e_ = A + hit[0]; e = min(lv, o[e_]) if sd > 0 else max(lv, o[e_]); u = (t[e_] - (T0 + n * D)) / D
                    for w in (1, -1): R.append({**bas, "вход": "против" if w > 0 else "по", "напр": sd * w, "вид": "касание", "t": int(t[e_]), "доля дня": u, "об день": (q[e_] - q[A]) / bs, "об 1ч": (q[e_] - q[max(e_ - 12, 0)]) * 24 / bs if e_ >= 6 else np.nan, "об 24ч": (q[e_] - q[max(e_ - 288, 0)]) / bs if e_ >= 288 else np.nan, "внутри": True, **outs(sd * w, e, e_, a, fc, None)})
                if out and Z < len(t) and len(j) > 280:
                    for w in (1, -1): R.append({**bas, "вход": "против" if w > 0 else "по", "напр": sd * w, "вид": "день", "t": int(t[Z]), "доля дня": 1, "об день": (q[Z] - q[A]) / bs, "внутри": bool(c[Z - 1] >= lv if sd > 0 else c[Z - 1] <= lv), **outs(sd * w, o[Z], Z, a, fc, None)})
        for e_ in g.integers(12, min(2880, len(t) - 1), 2):
            for sd in (1, -1): R.append({**cm, "ур": "-", "напр": sd, "день": int(dd[e_]) + 1, "вид": "случайно", "t": int(t[e_]), "об день": np.nan, "об 1ч": (q[e_] - q[e_ - 12]) * 24 / bs, **outs(sd, o[e_], e_, a, fc, None)})
    return R


if __name__ == "__main__":
    if os.environ["MODE"] == "shard":
        a, b = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); U = [s for s in Hst.list_symbols() if s not in S.LC.STOCKS and s not in S.L3.TRADFI and s not in ("SNDKUSDT", "BTCUSDT", "ETHUSDT")]
        U = [x for x in os.environ.get("ONLY", "").split(",") if x] or U
        with ProcessPoolExecutor(4) as ex: R = [x for y in ex.map(one, sorted(U)[a::b]) for x in y]
        os.makedirs(f"{OUT}/parts", exist_ok=True); pd.DataFrame(R).to_parquet(f"{OUT}/parts/p{a}.parquet"); print(len(R))
        if os.environ.get("ONLY"): x = pd.DataFrame(R); x = x[(x.t0 >= 1788900000000) & (x["ур"] != "-")]; print(x[["t0", "x", "ур", "край", "вход", "день", "№", "вид", "t", "об день", "об 1ч", "внутри", "с10 т0 14д", "с10 тп 14д", "с15 тп 14д"]].assign(t=lambda d: pd.to_datetime(d.t, unit="ms")).round(2).to_string())
    else:
        x = pd.concat(pd.read_parquet(f) for f in sorted(glob.glob(f"{OUT}/parts/*.parquet"))); f = x.select_dtypes("float").columns; x[f] = x[f].astype("float32"); x.to_parquet(f"{OUT}/all.parquet", compression="zstd", compression_level=15); print(len(x), x.s.nunique(), os.path.getsize(f"{OUT}/all.parquet") / 1e6, x.groupby(["вид", "ур", "край", "вход"], dropna=False).size())
