"""Теханализ на 4h: шорт альтов, 2021–2026. 23.12.2026. Все фьючерсы Binance (и делистнутые), без акций. Всё — по закрытым свечам, вершины подтверждены 4 свечами справа. Вход — открытие следующей свечи.
Сетапы: см. setups(). Выходы: A — стоп за максимум 20 свечей (3–20%), тейк 2 риска, до 17 дней; B — тот же стоп, выход при закрытии выше VWMA50; C — стоп 10 / тейк 20 / 14 дней; D — стоп 20 / 14 дней. Фандинг, −0,3%.
«случайно» — случайные свечи тех же монет с теми же выходами (контроль)."""
import datetime as dt, glob, os, zlib
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import slide26_fetch as S
Hst, PL = S.Hst, S.PL; OUT = "results/ta_short"; A0, A1 = dt.date(2020, 12, 1), dt.date(2026, 12, 21); BAR = 14_400_000


def load(s):
    b = f"{Hst.ARCHIVE}/data/futures/um"; P = []
    for m in Hst.months(A0, A1):
        if (m.year, m.month) == (2026, 12): P += [PL.zip_csv(f"{b}/daily/klines/{s}/4h/{s}-4h-2026-12-{d:02d}.zip") for d in range(1, 22)]
        else: P.append(PL.zip_csv(f"{b}/monthly/klines/{s}/4h/{s}-4h-{m:%Y-%m}.zip"))
    P = [p for p in P if p is not None]
    if not P: return None
    k = pd.concat(P); k = k[pd.to_numeric(k.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4, 5, 7]].astype(float).set_axis(["t", "o", "h", "l", "c", "v", "q"], axis=1).drop_duplicates("t").sort_values("t").reset_index(drop=True); k = k[k.q > 0].reset_index(drop=True)
    if len(k) < 300: return None
    a, z = (pd.to_datetime(k.t.iloc[i], unit="ms").date() for i in (0, -1)); F = [PL.zip_csv(f"{b}/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip") for m in Hst.months(a, z)]; F = [f for f in F if f is not None]; fc = np.zeros(len(k))
    if F: f = pd.concat(F); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1).sort_values("t"); cs = np.r_[0, f.r.cumsum().to_numpy()] * 100; fc = cs[np.searchsorted(f.t.to_numpy(), k.t.to_numpy() + 60000, side="right")]
    return k, fc


def setups(k):
    o, h, l, c, v = (k[x].to_numpy() for x in "ohlcv"); n = len(k); C = k.c; vw = ((C * k.v).rolling(50).sum() / k.v.rolling(50).sum()).to_numpy(); e20, e50 = C.ewm(span=20).mean().to_numpy(), C.ewm(span=50).mean().to_numpy(); ma300 = C.rolling(300, min_periods=200).mean().to_numpy()
    d = C.diff(); up, dn = d.clip(lower=0).ewm(alpha=1 / 14).mean(), (-d.clip(upper=0)).ewm(alpha=1 / 14).mean(); rsi = (100 - 100 / (1 + up / dn)).to_numpy(); m20 = C.rolling(20).mean(); sd = C.rolling(20).std(); bw = (4 * sd / m20); sq = (bw <= bw.rolling(180, min_periods=100).quantile(.1)).rolling(6).max().to_numpy(); bbl = (m20 - 2 * sd).to_numpy()
    macd = C.ewm(span=12).mean() - C.ewm(span=26).mean(); sg = macd.ewm(span=9).mean(); mh = (macd - sg).to_numpy(); macd = macd.to_numpy(); above = pd.Series(c > vw).rolling(24).mean().to_numpy(); hi60 = k.h.rolling(60).max().shift(1).to_numpy(); lo60 = k.l.rolling(60).min().shift(1).to_numpy(); q5 = k.q.rolling(50).median().shift(1).to_numpy()
    K = 4; ph = np.zeros(n, bool); pl = np.zeros(n, bool)
    for i in range(K, n - K): ph[i] = h[i] == h[i - K:i + K + 1].max(); pl[i] = l[i] == l[i - K:i + K + 1].min()
    PH, PLw = np.flatnonzero(ph), np.flatnonzero(pl); E = []; brk = (-99, 0.)
    for i in range(300, n - 1):
        x = c[i]; p = c[i - 1]; a = PH[:np.searchsorted(PH, i - K, side="right")][-5:]; b = PLw[:np.searchsorted(PLw, i - K, side="right")][-5:]
        if p >= vw[i - 1] and x < vw[i] and above[i - 1] >= .8: E.append((i, "пробой VWMA50 вниз"))
        if vw[i] < vw[i - 12] and h[i] >= vw[i] * .995 and x < vw[i] * .99 and above[i - 1] <= .2 and x < o[i]: E.append((i, "отбой от VWMA50 снизу"))
        if len(a) >= 2 and 8 <= a[-1] - a[-2] <= 80 and i - a[-1] <= 40:
            nk = l[a[-2]:a[-1] + 1].min(); top = max(h[a[-1]], h[a[-2]])
            if abs(h[a[-1]] / h[a[-2]] - 1) <= .03 and nk <= top * .93 and p >= nk > x and top >= h[max(0, a[-2] - 60):a[-2] + 1].max() * .99: E.append((i, "двойная вершина"))
        if len(a) >= 3 and a[-1] - a[-3] <= 120 and i - a[-1] <= 40:
            L_, M_, R_ = h[a[-3]], h[a[-2]], h[a[-1]]; nk = min(l[a[-3]:a[-2] + 1].min(), l[a[-2]:a[-1] + 1].min())
            if M_ > L_ * 1.03 and M_ > R_ * 1.03 and abs(L_ / R_ - 1) <= .06 and p >= nk > x: E.append((i, "голова и плечи"))
            lows = b[b > a[-3]]
            if L_ > M_ * 1.01 and M_ > R_ * 1.01 and len(lows) >= 2 and l[lows].max() / l[lows].min() <= 1.025 and p >= l[lows].min() > x: E.append((i, "нисходящий треугольник"))
        if p >= lo60[i - 1] and x < lo60[i]:
            near = (l[b] <= lo60[i] * 1.02).sum()
            E.append((i, "пробой уровня 10 дней")); E += [(i, "пробой уровня с 2+ касаниями")] if near >= 2 else []; brk = (i, lo60[i])
        if 3 <= i - brk[0] <= 30 and h[i] >= brk[1] * .99 and x < brk[1] and x < o[i] and c[brk[0] + 1:i].min() < brk[1] * .97: E.append((i, "ретест пробитого уровня")); brk = (-99, 0.)
        if len(b) and len(a) and i - b[-1] >= 8 and i - b[-1] <= 36:
            j = b[-1]; tp = h[max(0, j - 18):j + 1].max(); r_ = h[j:i].max(); dep = 1 - l[j] / tp
            if dep >= .12 and .2 <= (r_ - l[j]) / (tp - l[j]) <= .6 and x < l[i - 6:i].min() and p >= l[i - 7:i - 1].min() and x > l[j]: E.append((i, "медвежий флаг"))
            if dep >= .2 and .5 <= (h[i] - l[j]) / (tp - l[j]) <= .7 and x < o[i] and (h[i] - max(o[i], x)) > (h[i] - l[i]) * .4: E.append((i, "отбой от Фибо 0,5–0,618"))
        if len(a) >= 2 and a[-1] - a[-2] <= 60 and i - a[-1] <= 20 and h[a[-1]] > h[a[-2]] * 1.005 and rsi[a[-1]] < rsi[a[-2]] - 4 and rsi[a[-2]] > 60 and p >= e20[i - 1] and x < e20[i]: E.append((i, "дивергенция RSI + уход под EMA20"))
        if h[i] > hi60[i] and x < hi60[i] and (h[i] - max(o[i], x)) > (h[i] - l[i]) * .5: E.append((i, "ложный пробой максимума"))
        if e20[i] < e50[i] and e20[i - 1] >= e50[i - 1]: E.append((i, "пересечение EMA20/50 вниз"))
        if mh[i] < 0 <= mh[i - 1] and macd[i] < 0: E.append((i, "MACD вниз под нулём"))
        if sq[i - 1] == 1 and p >= bbl[i - 1] and x < bbl[i]: E.append((i, "сжатие Боллинджера вниз"))
        if rsi[i] < 70 <= rsi[i - 1] and rsi[i - 12:i].max() > 80: E.append((i, "RSI вышел из 80+"))
        if len(a) >= 3 and h[a[-1]] < h[a[-2]] < h[a[-3]] and len(b) >= 2 and l[b[-1]] < l[b[-2]] and p >= l[b[-1]] > x: E.append((i, "тренд вниз: новый минимум"))
        if len(a) >= 2 and h[a[-1]] < h[a[-2]] * .98 and i == a[-1] + K and x < vw[i]: E.append((i, "пониж. вершина под VWMA50"))
    return E, vw, ma300, rsi, q5


def one(s):
    try: x = load(s)
    except Exception as e: print(s, repr(e)); return []  # noqa: BLE001
    if x is None: return []
    k, fc = x; t, o, h, l, c, q = (k[z].to_numpy() for z in ("t", "o", "h", "l", "c", "q")); E, vw, ma, rsi, q5 = setups(k); n = len(k); g = np.random.default_rng(zlib.crc32(s.encode())); E += [(int(i), "случайно") for i in g.integers(300, n - 1, max(1, n // 40))]
    sq30 = k.q.rolling(180).median().to_numpy() * 6 / 1e6; R = []; hh = k.h.rolling(20).max().to_numpy(); last = {}
    for i, nm in sorted(E):
        if i - last.get(nm, -99) < 18 or not sq30[i] >= 1 or i + 2 >= n: continue
        last[nm] = i; e = o[i + 1]; st = float(np.clip(hh[i] * 1.005 / e - 1, .03, .2)); r = {"s": s, "t": int(t[i + 1]), "сетап": nm, "стоп%": st * 100, "объём x": q[i] / q5[i] if q5[i] else np.nan, "ниже MA50д": bool(c[i] < ma[i]), "rsi": rsi[i], "ход30": (c[i] / c[i - 180] - 1) * 100, "оборот": sq30[i]}
        for lab, sp, tk, mx in (("A", st, 2 * st, 102), ("B", st, None, 102), ("C", .1, .2, 84), ("D", .2, None, 84)):
            z = min(i + 1 + mx, n); H_, L_ = h[i + 1:z], l[i + 1:z]; w = np.flatnonzero(H_ >= e * (1 + sp)); js = w[0] if len(w) else 10 ** 6; jt = 10 ** 6; px = c[z - 1]; j = z - i - 2
            if tk: w = np.flatnonzero(L_ <= e * (1 - tk)); jt = w[0] if len(w) else jt; pt = e * (1 - tk)
            if lab == "B": w = np.flatnonzero(c[i + 1:z] > vw[i + 1:z]); w = w[w >= 1]; jt = w[0] if len(w) else jt; pt = c[i + 1 + jt] if jt < 10 ** 6 else 0
            if js <= jt and js < 10 ** 6: px = max(e * (1 + sp), o[i + 1 + js]); j = js
            elif jt < 10 ** 6: px = pt; j = jt
            r[lab] = (1 - min(px / e, 3)) * 100 + fc[i + 1 + j] - fc[i] * 0 - fc[i + 1] - .3; r[lab + "дн"] = (j + 1) / 6
        R.append(r)
    return R


if __name__ == "__main__":
    if os.environ["MODE"] == "shard":
        k, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); U = [s for s in Hst.list_symbols() if s not in S.LC.STOCKS and s not in S.L3.TRADFI and s not in ("SNDKUSDT", "BTCUSDT", "ETHUSDT")]
        with ProcessPoolExecutor(4) as ex: R = [x for y in ex.map(one, sorted(U)[k::n]) for x in y]
        os.makedirs(f"{OUT}/parts", exist_ok=True); pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k}.csv", index=False, float_format="%.4f"); print(len(R))
    else:
        A = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv")]); A.to_csv(f"{OUT}/daily.csv.gz", index=False); print(len(A))
