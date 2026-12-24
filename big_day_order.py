"""Огромная свеча → первый выход за тело на малом объёме → УСЛОВНЫЙ ОРДЕР на уровне закрытия сигнальной свечи (обратно); не сработал за 8 дней → вход в противоположную сторону. Идея Анастасии 24.12.2026 (пример SKL 29.11.2025). Данные и выходы — как big_day.py."""
import datetime as dt, glob, os, zlib
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import slide26_fetch as S
Hst, PL = S.Hst, S.PL; OUT = "results/big_day_order"; A0, LAST = dt.date(2020, 12, 1), dt.date(2026, 12, 22); D = 86_400_000; M5 = 300_000; B = f"{Hst.ARCHIVE}/data/futures/um"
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
    for H in (1, 3, 7, 14): r[f"ход {H}д"] = (C[H * 288 - 1] - 1) * 100 + fd(H * 288 - 1) - .2 if len(C) >= H * 288 else np.nan        # без стопа и тейка
    r["макс плюс 14д"], r["макс минус 14д"] = (F.max() - 1) * 100, (W.min() - 1) * 100; q = f(F >= 1.1); u = f(W <= .9); r["раньше +10 чем −10"] = np.nan if min(q, u) == 10 ** 7 else float(q < u)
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
    for i in I:
        T0 = int(d.t[i]) + D; O_, C_ = d.o[i], d.c[i]; hi, lo = max(O_, C_), min(O_, C_); P = []; bk = None
        for n in range(1, 11):                                                        # первый день, закрывшийся за телом
            if i + n >= len(d) or d.t[i + n] - d.t[i] != n * D: break
            if d.c[i + n] > hi or d.c[i + n] < lo: bk = (n, 1 if d.c[i + n] < lo else -1); break
        if not bk: continue
        n, sd = bk; Tb = int(d.t[i + n]) + D                                           # sd: +1 вышли вниз (ждём возврата вверх, лонг), −1 вышли вверх
        for m in Hst.months(pd.to_datetime(Tb, unit="ms").date(), min(pd.to_datetime(Tb + 28 * D, unit="ms").date(), LAST)):
            if m not in cache: cache[m] = kl(s, "5m", [m])
            if cache[m] is not None: P.append(cache[m])
        if not P: continue
        k = pd.concat(P); k = k[(k.t >= Tb) & (k.t < Tb + 28 * D)]
        if len(k) < 300 or k.t.iloc[0] != Tb: continue
        a = tuple(k[z].to_numpy() for z in ("t", "o", "h", "l", "c")); t, o, h, l, c = a; fc = fr[np.searchsorted(ft, t + 60000, side="right")]
        b = {"s": s, "t0": T0, "x": d.x[i], "сиг$M": d.q[i] / 1e6, "зел": C_ >= O_, "тело%": (C_ / O_ - 1) * 100, "край": sd, "день": n, "об": d.q[i + n] / d.base[i], "tb": Tb}
        for ln, lv in (("закрытие", C_), ("дальний край", hi if sd > 0 else lo)):
            w = np.flatnonzero(h >= lv) if sd > 0 else np.flatnonzero(l <= lv); e_ = int(w[0]) if len(w) else 10 ** 9; b0 = {**b, "ур": ln, "до уровня%": abs(lv / o[0] - 1) * 100, "дней до касания": (t[e_] - Tb) / D if e_ < 10 ** 9 else np.nan}
            if e_ < 10 ** 9 and t[e_] < Tb + 12 * D: e = max(lv, o[e_]) if sd > 0 else min(lv, o[e_]); R.append({**b0, "нога": "ордер", "напр": sd, "t": int(t[e_]), **outs(sd, e, e_, a, fc, None)})
            for N in (3, 5, 8, 12):
                z = int(np.searchsorted(t, Tb + N * D))
                if e_ >= z and z < len(t): R.append({**b0, "нога": f"ждали {N}", "напр": -sd, "t": int(t[z]), **outs(-sd, o[z], z, a, fc, None)})
        for N in (0, 8):                                                             # контроль: просто войти в обе стороны без ордера
            z = int(np.searchsorted(t, Tb + N * D))
            if z < len(t):
                for q in (1, -1): R.append({**b, "ур": "-", "нога": f"сразу день {N}", "напр": q, "t": int(t[z]), **outs(q, o[z], z, a, fc, None)})
    return R


if __name__ == "__main__":
    if os.environ["MODE"] == "shard":
        a, b = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); U = [s for s in Hst.list_symbols() if s not in S.LC.STOCKS and s not in S.L3.TRADFI and s not in ("SNDKUSDT", "BTCUSDT", "ETHUSDT")]
        U = [x for x in os.environ.get("ONLY", "").split(",") if x] or U
        with ProcessPoolExecutor(4) as ex: R = [x for y in ex.map(one, sorted(U)[a::b]) for x in y]
        os.makedirs(f"{OUT}/parts", exist_ok=True); pd.DataFrame(R).to_parquet(f"{OUT}/parts/p{a}.parquet"); print(len(R))
        if os.environ.get("ONLY"): x = pd.DataFrame(R); x = x[(x.t0 == 1764460800000)]; print(x[["s", "x", "край", "день", "об", "ур", "до уровня%", "дней до касания", "нога", "напр", "t", "ход 7д", "ход 14д", "макс плюс 14д", "макс минус 14д", "с10 т10 14д"]].assign(t=lambda d: pd.to_datetime(d.t, unit="ms").astype(str)).to_string())
    else:
        x = pd.concat(pd.read_parquet(f) for f in sorted(glob.glob(f"{OUT}/parts/*.parquet"))); x = x[[c for c in x if not c.startswith("в ")]]; x.to_csv(f"{OUT}/all.csv.gz", index=False, float_format="%.5g"); print(len(x), x.s.nunique(), os.path.getsize(f"{OUT}/all.csv.gz") / 1e6)
