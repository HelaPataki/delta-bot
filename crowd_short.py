"""Крайняя толпа в шортах → лонг, БЕЗ условия на огромный объём. 24.12.2026. Все фьючерсы Binance (и делистнутые), дни 12.2021–12.2026.
Каждый день в 00:00 UTC: L/S всех счетов (metrics, последняя запись дня), топы, OI, оборот дня к медиане 20 дней, ход цены. Вход по открытию часа 00:00 и через 1/4/12 ч.
Выходы по 1h (стоп раньше тейка в одной свече), фандинг, −0,2%. Сохраняем все дни с L/S<1 и 4% остальных (контроль)."""
import datetime as dt, glob, os, zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import numpy as np, pandas as pd
import big_day as G
Hst, PL, S, B, D = G.Hst, G.PL, G.S, G.B, G.D; OUT = "results/crowd_short"; H = 3_600_000
EX = [(10, "п"), (15, "п"), (20, "п"), (30, "п"), (10, 20), (20, 30), (15, 0)]


def outs(o, h, l, c, i, fc):
    n = min(336, len(o) - i); e = o[i]; O, F, W, C = o[i:i + n] / e, h[i:i + n] / e, l[i:i + n] / e, c[i:i + n] / e; f = lambda m: int(np.argmax(m)) if m.any() else 10 ** 7; pk = np.maximum.accumulate(np.r_[1, F[:-1]]); on = pk >= 1.2; r = {}
    for s, tk in EX:
        S_ = 1 - s / 100; js = f(W <= S_); j2 = f(F >= 1 + tk / 100) if tk in (20, 30) else f(on & (W <= pk * .9)) if tk == "п" else 10 ** 7; k = f"с{s} т{tk}"
        if min(js, j2) < n:
            if js <= j2 and not (tk == "п" and j2 == js): j, p = js, min(S_, O[js])
            else: j = j2; p = 1 + tk / 100 if tk != "п" else min(pk[j] * .9, O[j])
        elif n >= 336: j, p = n - 1, C[-1]
        else: r[k] = np.nan; continue
        r[k] = (p - 1) * 100 - (fc[i + j] - fc[i]) - .2; r["дн " + k] = (j + 1) / 24
    return r


def met(a):
    s, d = a
    try: z = PL.zip_csv(f"{B}/daily/metrics/{s}/{s}-metrics-{d:%Y-%m-%d}.zip")
    except Exception: return None  # noqa: BLE001
    if z is None or len(z) < 20: return None
    z.columns = z.iloc[0]; z = z[1:].sort_values("create_time"); g = lambda c, i=-1: (lambda v: float(v.iloc[i]) if len(v) else np.nan)(pd.to_numeric(z[c], errors="coerce").dropna())
    return (pd.Timestamp(d).value // 10 ** 6, g("count_long_short_ratio"), g("count_toptrader_long_short_ratio"), g("sum_toptrader_long_short_ratio"), g("sum_open_interest_value"), g("count_long_short_ratio", 0))


def one(s):
    try: return calc(s)
    except Exception as e: print(s, repr(e), flush=True); return []  # noqa: BLE001


def calc(s):
    ms = list(Hst.months(dt.date(2021, 11, 1), G.LAST)); d = G.kl(s, "1d", ms)
    if d is None or len(d) < 30: return []
    k = G.kl(s, "1h", ms); t, o, h, l, c = (k[z].to_numpy() for z in ("t", "o", "h", "l", "c"))
    F = [PL.zip_csv(f"{B}/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip") for m in ms if m <= dt.date(2026, 11, 1) and m >= pd.to_datetime(d.t[0], unit="ms").date().replace(day=1)]; F = [f for f in F if f is not None]; fc = np.zeros(len(t))
    if F: f = pd.concat(F); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1).sort_values("t"); fc = (np.r_[0, f.r.cumsum().to_numpy()] * 100)[np.searchsorted(f.t.to_numpy(), t + 60000, side="right")]
    d["x"] = d.q / d.q.rolling(20).median().shift(1); d["r1"] = (d.c / d.o - 1) * 100
    for n in (3, 7, 30): d[f"r{n}"] = (d.c / d.c.shift(n) - 1) * 100
    d["q20"] = d.q.rolling(20).median() / 1e6; d["xm10"] = d.x.shift(1).rolling(10, min_periods=1).max(); d["hi10"] = d.c / d.c.shift(1).rolling(10, min_periods=5).max() - 1
    with ThreadPoolExecutor(12) as ex: M = [x for x in ex.map(met, [(s, pd.to_datetime(a, unit="ms").date()) for a in d.t[20:] if a >= 1638316800000]) if x]
    if not M: return []
    d = d.merge(pd.DataFrame(M, columns=["t", "ls", "top", "topv", "oi", "ls_open"]), on="t", how="left"); d["lsp"] = d.ls.shift(1); d["oi1"] = (d.oi / d.oi.shift(1) - 1) * 100; g = np.random.default_rng(zlib.crc32(s.encode())); R = []
    for r in d.itertuples():
        if not r.ls > 0 or r.Index < 20 or (r.ls >= 1 and g.random() > .04): continue
        i = int(np.searchsorted(t, r.t + D))
        if i + 13 >= len(t) or t[i] != r.t + D: continue
        z = {"s": s, "t": str(int(r.t + D)), "ls": r.ls, "lsp": r.lsp, "top": r.top, "topv": r.topv, "oi1": r.oi1, "oi": r.oi / 1e6, "x": r.x, "xm10": r.xm10, "q": r.q / 1e6, "q20": r.q20, "r1": r.r1, "r3": r.r3, "r7": r.r7, "r30": r.r30, "hi10": r.hi10 * 100, **outs(o, h, l, c, i, fc)}
        for n in (1, 4, 12): q = outs(o, h, l, c, i + n, fc); z[f"+{n}ч"] = q["с15 тп"]
        R.append(z)
    return R


if __name__ == "__main__":
    if os.environ["MODE"] == "shard":
        a, b = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); U = [s for s in Hst.list_symbols() if s not in S.LC.STOCKS and s not in S.L3.TRADFI and s not in ("SNDKUSDT", "BTCUSDT", "ETHUSDT")]
        U = [x for x in os.environ.get("ONLY", "").split(",") if x] or U
        with ProcessPoolExecutor(4) as ex: R = [x for y in ex.map(one, sorted(U)[a::b]) for x in y]
        os.makedirs(f"{OUT}/parts", exist_ok=True); x = pd.DataFrame(R); x.to_csv(f"{OUT}/parts/p{a}.csv", index=False, float_format="%.5g"); print(len(x))
        if os.environ.get("ONLY"): print(x[x.ls < .7].tail(8).T.to_string())
    else:
        x = pd.concat(pd.read_csv(f) for f in sorted(glob.glob(f"{OUT}/parts/*.csv"))); x.to_csv(f"{OUT}/all.csv.gz", index=False); print(len(x), x.s.nunique(), os.path.getsize(f"{OUT}/all.csv.gz") / 1e6)
