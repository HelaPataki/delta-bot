"""Smart Money Concepts на 4h, шорт альтов, 2021–2026. 23.12.2026. Данные, выходы и контроль — как в ta_short.py. Всё по закрытым свечам; вершины/впадины подтверждены 4 свечами справа.
Понятия: BOS вниз — закрытие ниже последней впадины при нисходящей структуре; CHoCH вниз — первое закрытие ниже последней впадины после восходящей структуры;
снятие ликвидности (sweep) — тень выше последней вершины / равных вершин, закрытие ниже; FVG — разрыв low[i−2] > high[i]; ордер-блок — последняя зелёная свеча перед импульсом, сломавшим структуру;
премиум — выше середины последнего диапазона (вершина–впадина). Вход: открытие следующей свечи после касания зоны и закрытия ниже её верха.
Выход E — стоп за верх зоны/снятую вершину (+0,5%, 2–20%), тейк — ближайшая впадина (ликвидность снизу), не меньше 1 риска, до 14 дней."""
import os, glob, zlib
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import ta_short as T
Hst, S = T.Hst, T.S; OUT = "results/smc_short"


def setups(k):
    o, h, l, c = (k[x].to_numpy() for x in "ohlc"); n = len(k); q = k.q.to_numpy(); q5 = k.q.rolling(50).median().shift(1).to_numpy(); atr = pd.Series(np.maximum(h[1:], c[:-1]) - np.minimum(l[1:], c[:-1])).rolling(30).mean().reindex(range(-1, n - 1)).to_numpy()
    K = 4; hi, lo = [], []; trend = 0; E = []; ob = []; fvg = []; swp = (-99, 0.); chi = -99; bl = bh = -1
    def add(i, nm, top, tgt): E.append((i, nm, top, tgt))
    for i in range(K * 2, n - 1):
        j = i - K
        if h[j] == h[j - K:i + 1].max(): hi.append(j)
        if l[j] == l[j - K:i + 1].min(): lo.append(j)
        if len(hi) < 3 or len(lo) < 3 or i < 300: continue
        H1, L1 = hi[-1], lo[-1]; tgt = min(l[x] for x in lo[-3:]); rng_h, rng_l = max(h[x] for x in hi[-3:]), tgt; mid = (rng_h + rng_l) / 2; red = c[i] < o[i]
        # снятие ликвидности сверху
        if h[i] > h[H1] and c[i] < h[H1] and max(h[H1 + 1:i], default=0) <= h[H1]:
            add(i, "снятие вершины", h[i], tgt); eqh = sum(abs(h[x] / h[H1] - 1) <= .006 for x in hi[-5:]) >= 2
            if eqh: add(i, "снятие РАВНЫХ вершин", h[i], tgt)
            if trend < 0: add(i, "снятие вершины в нисх. структуре", h[i], tgt)
            swp = (i, h[i])
        # слом структуры
        if c[i] > h[H1] and bh != H1: trend = 1; bh = H1
        if c[i] < l[L1] and bl != L1:
            bl = L1; was = trend; trend = -1; big = (o[i] - c[i]) > 1.0 * atr[i]
            if was > 0:
                add(i, "CHoCH вниз", h[H1], tgt); chi = i
                if i - swp[0] <= 30: add(i, "снятие + CHoCH", max(swp[1], h[i]), min(l[x] for x in lo[-6:]))
            else: add(i, "BOS вниз", h[H1], c[i] * .9)
            a = next((x for x in range(i, max(i - 12, 0), -1) if c[x] > o[x]), None)             # ордер-блок: последняя зелёная перед импульсом
            if a is not None and (h[a] - c[i]) > 1.5 * atr[i]: ob.append([a, l[a], h[a], i, was > 0, i - swp[0] <= 30])
        if l[i - 2] > h[i] * 1.004 and c[i - 1] < o[i - 1]: fvg.append([i, h[i], l[i - 2], trend < 0])
        # возвраты в зоны
        for z in ob[:]:
            if i - z[3] > 90 or c[i] > z[2]: ob.remove(z); continue
            if i > z[3] + 2 and h[i] >= z[1] and c[i] < z[2]:
                add(i, "возврат в ордер-блок", z[2], tgt)
                if red: add(i, "ордер-блок + красная свеча", z[2], tgt)
                if z[4]: add(i, "ордер-блок после CHoCH", z[2], tgt)
                if z[4] and z[5]: add(i, "МОДЕЛЬ: снятие → CHoCH → ордер-блок", z[2], tgt)
                if c[i] > mid: add(i, "ордер-блок в премиуме", z[2], tgt)
                if any(f[1] <= z[2] and f[2] >= z[1] for f in fvg): add(i, "ордер-блок + FVG", z[2], tgt)
                ob.remove(z)
        for f in fvg[:]:
            if i - f[0] > 60 or c[i] > f[2]: fvg.remove(f); continue
            if i > f[0] + 1 and h[i] >= (f[1] + f[2]) / 2 and c[i] < f[2]:
                add(i, "возврат в FVG", f[2], tgt)
                if f[3] and trend < 0: add(i, "FVG по тренду вниз", f[2], tgt)
                if chi > 0 and 0 <= i - chi <= 40: add(i, "FVG после CHoCH", f[2], tgt)
                fvg.remove(f)
    return E, q5


def one(s):
    try: x = T.load(s)
    except Exception as e: print(s, repr(e)); return []  # noqa: BLE001
    if x is None: return []
    k, fc = x; t, o, h, l, c, q = (k[z].to_numpy() for z in ("t", "o", "h", "l", "c", "q")); E, q5 = setups(k); n = len(k); g = np.random.default_rng(zlib.crc32(s.encode())); hh = k.h.rolling(20).max().to_numpy(); ll = k.l.rolling(40).min().to_numpy(); E += [(int(i), "случайно", hh[i], ll[i]) for i in g.integers(300, n - 1, max(1, n // 40))]
    sq = k.q.rolling(180).median().to_numpy() * 6 / 1e6; ma = k.c.rolling(300, min_periods=200).mean().to_numpy(); R = []; last = {}
    for i, nm, top, tgt in sorted(E):
        if i - last.get(nm, -99) < 18 or not sq[i] >= 1 or i + 2 >= n: continue
        last[nm] = i; e = o[i + 1]; st = float(np.clip(top * 1.005 / e - 1, .02, .2)); tk = float(np.clip(1 - tgt / e, st, .5)); r = {"s": s, "t": int(t[i + 1]), "сетап": nm, "стоп%": st * 100, "тейк%": tk * 100, "ниже MA50д": bool(c[i] < ma[i]), "объём x": q[i] / q5[i] if q5[i] else np.nan, "оборот": sq[i], "ход30": (c[i] / c[i - 180] - 1) * 100}
        for lab, sp, tp, mx in (("A", st, 2 * st, 84), ("E", st, tk, 84), ("C", .1, .2, 84), ("D", .2, None, 84)):
            z = min(i + 1 + mx, n); w = np.flatnonzero(h[i + 1:z] >= e * (1 + sp)); js = w[0] if len(w) else 10 ** 6; jt = 10 ** 6; px, j = c[z - 1], z - i - 2
            if tp: w = np.flatnonzero(l[i + 1:z] <= e * (1 - tp)); jt = w[0] if len(w) else jt
            if js <= jt and js < 10 ** 6: px, j = max(e * (1 + sp), o[i + 1 + js]), js
            elif jt < 10 ** 6: px, j = e * (1 - tp), jt
            r[lab] = (1 - min(px / e, 3)) * 100 + fc[i + 1 + j] - fc[i + 1] - .3; r[lab + "дн"] = (j + 1) / 6
        R.append(r)
    return R


if __name__ == "__main__":
    if os.environ["MODE"] == "shard":
        a, b = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); U = [s for s in Hst.list_symbols() if s not in S.LC.STOCKS and s not in S.L3.TRADFI and s not in ("SNDKUSDT", "BTCUSDT", "ETHUSDT")]
        with ProcessPoolExecutor(4) as ex: R = [x for y in ex.map(one, sorted(U)[a::b]) for x in y]
        os.makedirs(f"{OUT}/parts", exist_ok=True); pd.DataFrame(R).to_csv(f"{OUT}/parts/p{a}.csv", index=False, float_format="%.4f"); print(len(R))
    else:
        A = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv")]); A.to_csv(f"{OUT}/daily.csv.gz", index=False); print(len(A))
