"""Огромный объём → первый выход за тело → ждём дневного ЗАКРЫТИЯ обратно на/за дальним краем тела сигнальной свечи → вход (лонг после выхода вниз, шорт после выхода вверх). Идея Анастасии 24.12.2026.
Плюс: сигнальная свеча — рекорд объёма за прошлые N дней (замечание по FHE). Дневные свечи для сигнала, 1h для хода цены; фандинг, −0,2%."""
import datetime as dt, glob, os
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import big_day as G, crowd_short as CS
Hst, PL, S, B, D = G.Hst, G.PL, G.S, G.B, G.D; OUT = "results/big_day_close"


def outs(sd, a, i, fc):
    o, h, l, c = a; n = min(336, len(o) - i); e = o[i]
    if sd > 0: O, F, W, C = o[i:i + n] / e, h[i:i + n] / e, l[i:i + n] / e, c[i:i + n] / e
    else: O, F, W, C = 2 - o[i:i + n] / e, 2 - l[i:i + n] / e, 2 - h[i:i + n] / e, 2 - c[i:i + n] / e
    r = {}; f = lambda m: int(np.argmax(m)) if m.any() else 10 ** 7; fd = lambda j: -sd * (fc[i + j] - fc[i]); pk = np.maximum.accumulate(np.r_[1, F[:-1]]); on = pk >= 1.2
    for q in (1, 3, 7, 14): r[f"ход {q}д"] = (C[q * 24 - 1] - 1) * 100 + fd(q * 24 - 1) - .2 if n >= q * 24 else np.nan
    r["макс плюс 14д"], r["макс минус 14д"] = (F.max() - 1) * 100, (W.min() - 1) * 100; q, u = f(F >= 1.1), f(W <= .9); r["раньше +10 чем −10"] = np.nan if min(q, u) == 10 ** 7 else float(q < u)
    for s in (5, 10, 15, 20, 30):
        S_ = 1 - s / 100; js = f(W <= S_)
        for tk in (10, 20, 30, 50, 0, "п"):
            j2 = f(on & (W <= pk * .9)) if tk == "п" else f(F >= 1 + tk / 100) if tk else 10 ** 7
            for hd in (7, 14):
                m = min(hd * 24, n); k = f"с{s} т{tk} {hd}д"
                if min(js, j2) < m:
                    if js <= j2 and not (tk == "п" and j2 == js): j, p = js, min(S_, O[js])
                    else: j = j2; p = 1 + tk / 100 if tk != "п" else min(pk[j] * .9, O[j])
                elif n >= hd * 24: j, p = m - 1, C[m - 1]
                else: r[k] = np.nan; continue
                r[k] = (p - 1) * 100 + fd(j) - .2; r["дн " + k] = (j + 1) / 24
    return r


def one(s):
    try: return calc(s)
    except Exception as e: print(s, repr(e), flush=True); return []  # noqa: BLE001


def calc(s):
    ms = list(Hst.months(G.A0, G.LAST)); d = G.kl(s, "1d", ms)
    if d is None or len(d) < 25: return []
    b = d.q.rolling(20).median().shift(1); x = d.q / b; I = np.flatnonzero((x >= 8) & (d.q >= 1e6) & (b > 0) & (d.index >= 20)); q, o1, h1, l1, c1, t1 = (d[z].to_numpy() for z in ("q", "o", "h", "l", "c", "t")); v = q / ((h1 + l1 + c1) / 3); w = (pd.Series(c1 * v).rolling(50).sum() / pd.Series(v).rolling(50).sum()).to_numpy(); E = []
    for i in I:
        hi, lo = max(o1[i], c1[i]), min(o1[i], c1[i]); bk = next((n for n in range(1, 11) if i + n < len(d) and (c1[i + n] > hi or c1[i + n] < lo)), None)
        if not bk: continue
        sd = 1 if c1[i + bk] < lo else -1; j0 = i + bk; rt = next((j for j in range(1, 21) if j0 + j < len(d) and (c1[j0 + j] >= hi if sd > 0 else c1[j0 + j] <= lo)), None)
        if rt: E.append((i, sd, bk, j0 + rt, rt, hi, lo))
    if not E: return []
    k = G.kl(s, "1h", ms); t = k.t.to_numpy(); a = tuple(k[z].to_numpy() for z in ("o", "h", "l", "c"))
    F = [PL.zip_csv(f"{B}/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip") for m in ms if m <= dt.date(2026, 11, 1) and m >= pd.to_datetime(d.t[0], unit="ms").date().replace(day=1)]; F = [f for f in F if f is not None]; fc = np.zeros(len(t))
    if F: f = pd.concat(F); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1).sort_values("t"); fc = (np.r_[0, f.r.cumsum().to_numpy()] * 100)[np.searchsorted(f.t.to_numpy(), t + 60000, side="right")]
    R = []
    for i, sd, bk, e, rt, hi, lo in E:
        T = int(t1[e]) + D; z = int(np.searchsorted(t, T))
        if z >= len(t) or t[z] != T: continue
        m = CS.met((s, pd.to_datetime(t1[e], unit="ms").date())); pm = lambda n: q[i] / q[max(0, i - n):i].max(); mv = lambda n: v[i] / v[max(0, i - n):i].max()
        R.append({"s": s, "t0": str(int(t1[i])), "t": str(T), "x": x[i], "сиг$M": q[i] / 1e6, "зел": c1[i] >= o1[i], "тело%": (hi / lo - 1) * 100, "рек10": pm(10), "рек20": pm(20), "рек30": pm(30), "рекш20": mv(20), "край": sd, "напр": sd, "день": bk, "об": q[i + bk] / b[i], "ждали": rt, "об возвр": q[e] / b[i], "запас%": sd * (c1[e] / (hi if sd > 0 else lo) - 1) * 100, "выше линии": bool(c1[e] > w[e]) if w[e] == w[e] else np.nan, "ls": m[1] if m else np.nan, "макс после%": (q[i + 1:e + 1].max() / q[i]), **outs(sd, a, z, fc)})
    return R


if __name__ == "__main__":
    if os.environ["MODE"] == "shard":
        A, N = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); U = [s for s in Hst.list_symbols() if s not in S.LC.STOCKS and s not in S.L3.TRADFI and s not in ("SNDKUSDT", "BTCUSDT", "ETHUSDT")]; U = [z for z in os.environ.get("ONLY", "").split(",") if z] or U
        with ProcessPoolExecutor(4) as ex: R = [z for y in ex.map(one, sorted(U)[A::N]) for z in y]
        os.makedirs(f"{OUT}/parts", exist_ok=True); z = pd.DataFrame(R); z.to_csv(f"{OUT}/parts/p{A}.csv", index=False, float_format="%.5g"); print(len(z))
        if os.environ.get("ONLY"): print(z.assign(a=pd.to_datetime(z.t0.astype("int64"), unit="ms").dt.date, b=pd.to_datetime(z.t.astype("int64"), unit="ms").dt.date)[["s", "a", "x", "рек20", "край", "день", "об", "ждали", "b", "об возвр", "ls", "ход 14д", "с15 тп 14д"]].tail(25).to_string())
    else:
        z = pd.concat(pd.read_csv(f, dtype={"t0": str, "t": str}) for f in sorted(glob.glob(f"{OUT}/parts/*.csv"))); z.to_csv(f"{OUT}/all.csv.gz", index=False); print(len(z), z.s.nunique())
